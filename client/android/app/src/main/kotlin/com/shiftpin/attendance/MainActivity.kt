package com.shiftpin.attendance

import android.Manifest
import android.content.ContentValues
import android.content.Intent
import android.content.pm.PackageManager
import androidx.core.net.toUri
import android.os.Bundle
import android.provider.MediaStore
import android.provider.Settings
import android.view.WindowManager
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout

class MainActivity : FlutterActivity() {
    private val scope = MainScope()
    private val verifier by lazy { DeviceProof(applicationContext) }
    private var active: Job? = null
    private var permission: CompletableDeferred<Unit>? = null
    private var channel: MethodChannel? = null
    private var inFront = false
    private var lastAccess: PhoneAccess? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        window.setHideOverlayWindows(true)
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "com.shiftpin.attendance/secure")
            .apply { setMethodCallHandler(::call) }
    }

    override fun onResume() {
        super.onResume()
        inFront = true
    }

    override fun onPause() {
        inFront = false
        super.onPause()
    }

    override fun onStop() {
        if (LiveGate.current == null && permission == null) active?.cancel()
        super.onStop()
    }

    override fun onDestroy() {
        channel?.setMethodCallHandler(null)
        scope.cancel()
        super.onDestroy()
    }

    private suspend fun ask(fine: Boolean) {
        // A completed SDK activity can return just before Flutter resumes.
        withTimeout(2500) { while (!inFront) delay(50) }
        val name = if (fine) Manifest.permission.ACCESS_FINE_LOCATION else Manifest.permission.CAMERA
        if (checkSelfPermission(name) == PackageManager.PERMISSION_GRANTED) return
        val wait = CompletableDeferred<Unit>()
        permission = wait
        try {
            val names = if (fine) arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION, name) else arrayOf(name)
            requestPermissions(names, 815)
            wait.await()
            if (checkSelfPermission(name) != PackageManager.PERMISSION_GRANTED) {
                deny(if (fine) "permission" else "camera", if (fine) "Allow precise location while using ShiftPin."
                    else "Allow front camera access to verify your face.")
            }
        } finally {
            permission = null
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, results: IntArray) {
        if (requestCode == 815) permission?.complete(Unit)
        else super.onRequestPermissionsResult(requestCode, permissions, results)
    }

    // The only pre-login navigation is a user-initiated trip to system Settings.
    // No setting is written. The regular resume check authorizes sign-in.
    private fun openDeveloperSettings(): Boolean {
        if (!inFront) return false
        try {
            requireAccess()
            return false
        } catch (failure: CheckFailure) {
            if (failure.reason != "developer_options") return false
        }
        for (action in listOf(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS, Settings.ACTION_SETTINGS)) {
            try {
                startActivity(Intent(action))
                return true
            } catch (_: android.content.ActivityNotFoundException) {
                // Some manufacturers expose only the general Settings activity.
            } catch (_: SecurityException) {
                // A managed phone may restrict the settings screen.
            }
        }
        return false
    }

    private fun call(call: MethodCall, result: MethodChannel.Result) {
        if (call.method == "cancel") {
            active?.cancel()
            result.success(true)
            return
        }
        if (call.method == "openDeveloperSettings") {
            result.success(openDeveloperSettings())
            return
        }
        // The access probe also runs while GPS, permissions or the camera are busy.
        // Cancellation must remain available even after policy revocation.
        try {
            val current = requireAccess()
            // Discard any existing managed session before offering personal sign-in.
            if (lastAccess == PhoneAccess.MANAGED && current != PhoneAccess.MANAGED) {
                throw CheckFailure("access", "Your phone settings changed. Sign in again.", "changed")
            }
            lastAccess = current
        } catch (failure: CheckFailure) {
            lastAccess = null
            active?.cancel()
            result.error(failure.code, failure.help, failure.reason)
            return
        }
        if (call.method == "access") {
            result.success(true)
            return
        }
        if (active?.isActive == true) {
            result.error("busy", "Finish the current check first.", null)
            return
        }
        val data = call.arguments as? Map<*, *> ?: emptyMap<String, Any>()
        active = scope.launch(start = CoroutineStart.LAZY) {
            try {
                val value: Any = when (call.method) {
                    "device" -> {
                        verifier.prepare()
                        true
                    }
                    "locate" -> {
                        ask(true)
                        requireAccess()
                        withTimeout(24000) { gps().first().fields() }
                    }
                    "proof" -> {
                        requirePolicy()
                        ask(true)
                        verifier.proof(data)
                    }
                    "liveness" -> {
                        requirePolicy()
                        ask(false)
                        requirePolicy()
                        val event = LiveGate(data)
                        check(LiveGate.current == null)
                        LiveGate.current = event
                        try {
                            startActivity(Intent(this@MainActivity, VerifyActivity::class.java))
                            withTimeout(95000) { event.done.await() }
                        } finally {
                            LiveGate.current = null
                            event.done.cancel()
                        }
                    }
                    "map" -> {
                        val lat = (data["lat"] as Number).toDouble()
                        val lon = (data["lon"] as Number).toDouble()
                        require(lat in -90.0..90.0 && lon in -180.0..180.0)
                        val url = "https://www.google.com/maps/search/?api=1&query=$lat%2C$lon".toUri()
                        startActivity(Intent(Intent.ACTION_VIEW, url))
                        true
                    }
                    "report" -> withContext(Dispatchers.IO) { writeReport(data) }
                    else -> {
                        result.notImplemented()
                        return@launch
                    }
                }
                requireAccess()
                result.success(value)
            } catch (e: CheckFailure) {
                result.error(e.code, e.help, e.reason)
            } catch (_: TimeoutCancellationException) {
                result.error("timeout", "Verification timed out. Check your connection and precise location.", null)
            } catch (_: CancellationException) {
                result.error("cancel", "The check was cancelled.", null)
            } catch (_: Exception) {
                result.error("unavailable", "This step is unavailable. Check your phone settings and retry.", null)
            }
        }
        active?.start()
    }

    private fun writeReport(data: Map<*, *>): Boolean {
        val filename = data["name"] as String
        require(Regex("""shifts-\d{4}-\d{2}-\d{2}\.csv""").matches(filename))
        val row = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, filename)
            put(MediaStore.MediaColumns.MIME_TYPE, "text/csv")
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val target = requireNotNull(contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, row))
        try {
            requireNotNull(contentResolver.openOutputStream(target)).use { it.write(data["bytes"] as ByteArray) }
            requireAccess()
            row.clear()
            row.put(MediaStore.MediaColumns.IS_PENDING, 0)
            check(contentResolver.update(target, row, null, null) == 1)
            return true
        } catch (error: Exception) {
            contentResolver.delete(target, null, null)
            throw error
        }
    }
}
