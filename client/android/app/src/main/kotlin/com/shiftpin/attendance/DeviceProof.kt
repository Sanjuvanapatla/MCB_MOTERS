package com.shiftpin.attendance

import android.Manifest
import android.content.Context
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.Debug
import android.os.Looper
import android.os.SystemClock
import android.os.UserManager
import android.provider.Settings
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.util.Base64
import com.google.android.play.core.integrity.IntegrityManagerFactory
import com.google.android.play.core.integrity.StandardIntegrityManager
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import org.json.JSONArray
import org.json.JSONObject

internal class CheckFailure(val code: String, val help: String, val reason: String? = null) : Exception(help)
internal fun deny(code: String, help: String): Nothing = throw CheckFailure(code, help)

internal enum class PhoneAccess { PERSONAL, MANAGED }

internal object Policy {
    // Android Settings treats an untouched switch as off on a provisioned
    // consumer build. Preserve invalid values and failed provider reads as unknown.
    fun switchValue(raw: String?, buildType: String, provisioned: () -> Boolean): Int? = when (raw) {
        "0" -> 0
        "1" -> 1
        null -> when {
            !provisioned() -> null
            buildType == "eng" -> 1
            buildType == "user" || buildType == "userdebug" -> 0
            else -> null
        }
        else -> null
    }

    // A device-wide restriction disables access to the setting. A restriction
    // scoped to a work profile or secondary user does not protect the phone.
    fun requirePhone(
        debuggable: Boolean, debugging: Boolean, restricted: Boolean, systemUser: Boolean,
        sdk: Int, developerOptions: Int?
    ): PhoneAccess {
        if (debuggable || debugging) {
            throw CheckFailure("access", "Use the approved release without a debugger.", "release")
        }
        if (!systemUser) {
            throw CheckFailure("access", "Open ShiftPin in the phone's main profile.", "profile")
        }
        if (restricted) return PhoneAccess.MANAGED
        // Android 17+ redacts the public setting to zero for third-party apps.
        // A redacted or unavailable value must never be treated as switch-off.
        if (sdk in 31..36) {
            if (developerOptions == 1) {
                throw CheckFailure("access", "Turn off Developer Options to sign in.", "developer_options")
            }
            if (developerOptions == 0) return PhoneAccess.PERSONAL
        }
        throw CheckFailure("access", "This phone cannot verify Developer Options.", "unverified")
    }

    fun requireAttendance(access: PhoneAccess) {
        if (access != PhoneAccess.MANAGED) {
            deny("device", "Use your assigned, managed phone for face setup and attendance. You can still sign in on this phone.")
        }
    }

    fun requireReading(mock: Boolean, age: Long, accuracy: Double, distance: Double, radius: Double) {
        if (mock) deny("location_source", "Use your phone’s real location sensor.")
        if (age !in 0L..6000L || !accuracy.isFinite() || accuracy <= 0.0 || !distance.isFinite()) {
            deny("stale", "Wait for a fresh GPS reading.")
        }
        if (distance > radius) deny("outside", "Move inside your assigned store radius.")
        if (accuracy > 20.0 || distance + 2 * accuracy > radius) {
            deny("uncertain", "Move closer to the store and wait for a precise GPS reading.")
        }
    }
}

internal data class Office(val latitude: Double, val longitude: Double, val radius: Double) {
    constructor(data: Map<*, *>) : this(
        (data["lat"] as Number).toDouble(),
        (data["lon"] as Number).toDouble(),
        (data["radius"] as Number).toDouble()
    )
    fun validate(location: Location) {
        val delta = FloatArray(1)
        Location.distanceBetween(latitude, longitude, location.latitude, location.longitude, delta)
        Policy.requireReading(location.isMock, location.ageMs(), location.accuracy.toDouble(), delta[0].toDouble(), radius)
    }
}

private fun Location.ageMs() = (SystemClock.elapsedRealtimeNanos() - elapsedRealtimeNanos) / 1_000_000
private fun Location.utcMs() = System.currentTimeMillis() - ageMs()

internal fun Location.fields(): Map<String, Any> = mapOf(
    "lat" to latitude, "lon" to longitude, "accuracy" to accuracy.toDouble(),
    "measured_at" to utcMs(), "mock" to isMock
)

internal fun Context.gps(): Flow<Location> = callbackFlow {
    val manager = getSystemService(LocationManager::class.java)
    if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED) {
        deny("permission", "Enable precise location for ShiftPin while using the app.")
    }
    if (!manager.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
        deny("gps", "Turn on precise location and try near the store entrance.")
    }
    val listener = object : LocationListener {
        override fun onLocationChanged(value: Location) {
            if (value.isMock) {
                close(CheckFailure("location_source", "Use your phone’s real location sensor."))
            } else if (value.hasAccuracy() && value.ageMs() in 0L..6000L) {
                trySend(value)
            }
        }
        override fun onProviderDisabled(provider: String) {
            close(CheckFailure("gps", "GPS was turned off."))
        }
    }
    manager.requestLocationUpdates(LocationManager.GPS_PROVIDER, 750L, 0f, listener, Looper.getMainLooper())
    awaitClose { manager.removeUpdates(listener) }
}

// Read on each check, including when returning from Android Settings.
internal fun Context.requireAccess(): PhoneAccess {
    try {
        val users = getSystemService(UserManager::class.java)
        val restricted = users.hasUserRestriction(UserManager.DISALLOW_DEBUGGING_FEATURES)
        val sdk = Build.VERSION.SDK_INT
        val developerOptions = if (sdk in 31..36 && !restricted) {
            val raw = Settings.Global.getString(contentResolver, Settings.Global.DEVELOPMENT_SETTINGS_ENABLED)
            Policy.switchValue(raw, Build.TYPE) {
                Settings.Global.getString(contentResolver, Settings.Global.DEVICE_PROVISIONED) == "1"
            }
        } else null
        return Policy.requirePhone(
            applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0,
            Debug.isDebuggerConnected() || Debug.waitingForDebugger(),
            restricted, users.isSystemUser, sdk, developerOptions
        )
    } catch (failure: CheckFailure) {
        throw failure
    } catch (_: Exception) {
        throw CheckFailure("access", "Unable to check the phone settings.", "unverified")
    }
}

internal fun Context.requirePolicy() {
    Policy.requireAttendance(requireAccess())
    if (BuildConfig.PLAY_PROJECT <= 0L) deny("setup", "This app is missing its Google Play configuration.")
}

private fun ByteArray.encoded(): String = Base64.encodeToString(this, Base64.NO_WRAP or Base64.NO_PADDING or Base64.URL_SAFE)

private fun deviceKey(): KeyStore.PrivateKeyEntry {
    val alias = "shiftpin-employee-v1"
    val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    if (!store.containsAlias(alias)) {
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setUnlockedDeviceRequired(true)
            .build()
        KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
            initialize(spec)
            generateKeyPair()
        }
    }
    val entry = store.getEntry(alias, null) as KeyStore.PrivateKeyEntry
    val info = KeyFactory.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore")
        .getKeySpec(entry.privateKey, KeyInfo::class.java)
    if (info.securityLevel != KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT &&
        info.securityLevel != KeyProperties.SECURITY_LEVEL_STRONGBOX) {
        deny("device", "Your phone must support a hardware-protected sign-in key.")
    }
    return entry
}

internal class DeviceProof(private val context: Context) {
    private var provider: StandardIntegrityManager.StandardIntegrityTokenProvider? = null

    suspend fun prepare() {
        context.requirePolicy()
        if (provider == null) {
            val request = StandardIntegrityManager.PrepareIntegrityTokenRequest.builder()
                .setCloudProjectNumber(BuildConfig.PLAY_PROJECT).build()
            provider = withTimeout(18000) {
                IntegrityManagerFactory.createStandard(context).prepareIntegrityToken(request).await()
            }
        }
    }

    suspend fun proof(data: Map<*, *>): Map<String, String> {
        prepare()
        val store = Office(data)
        val after = (data["after"] as Number).toLong()
        val started = SystemClock.elapsedRealtimeNanos()
        val samples = mutableListOf<Location>()
        withTimeout(24000) {
            context.gps().first { fix ->
                if (fix.elapsedRealtimeNanos < started || fix.utcMs() <= after) return@first false
                context.requirePolicy()
                store.validate(fix)
                if (samples.isEmpty()) samples.add(fix)
                val interval = (fix.elapsedRealtimeNanos - samples.first().elapsedRealtimeNanos) / 1_000_000
                if (interval > 6000) samples[0] = fix
                if (interval in 500..6000) samples.add(fix)
                samples.size == 2
            }
        }
        val (payload, signature) = withContext(Dispatchers.IO) {
            val key = deviceKey()
            context.requirePolicy()
            val content = JSONObject().apply {
                put("domain", "shiftpin.attendance.v1")
                put("action", data["action"])
                put("phase", data["phase"])
                put("nonce", data["nonce"])
                put("platform", "android")
                put("key", key.certificate.publicKey.encoded.encoded())
                put("debugged", false)
                put("policy_restricted", true)
                put("physical_device", true)
                put("readings", JSONArray(samples.map { JSONObject(it.fields()) }))
            }.toString()
            val signature = Signature.getInstance("SHA256withECDSA").run {
                initSign(key.privateKey)
                update(content.toByteArray())
                sign().encoded()
            }
            content to signature
        }
        val hash = MessageDigest.getInstance("SHA-256").digest(payload.toByteArray()).encoded()
        val request = StandardIntegrityManager.StandardIntegrityTokenRequest.builder().setRequestHash(hash).build()
        val integrity = try {
            withTimeout(8000) { requireNotNull(provider).request(request).await().token() }
        } catch (e: Exception) {
            provider = null
            throw e
        }
        context.requirePolicy()
        return mapOf("payload" to payload, "signature" to signature, "integrity" to integrity)
    }
}
