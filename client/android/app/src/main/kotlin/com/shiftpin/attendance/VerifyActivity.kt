package com.shiftpin.attendance

import android.os.Bundle
import android.os.SystemClock
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.lifecycle.lifecycleScope
import com.amplifyframework.auth.AWSCredentials
import com.amplifyframework.auth.AWSCredentialsProvider
import com.amplifyframework.auth.AuthException
import com.amplifyframework.core.Consumer
import com.amplifyframework.ui.liveness.ui.FaceLivenessDetector
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// Never send streaming credentials through intents, saved state or persistent storage.
internal class LiveGate(val input: Map<*, *>) {
    val done = CompletableDeferred<Boolean>()
    companion object {
        var current: LiveGate? = null
    }
}

private class SessionCredentials(data: Map<*, *>) : AWSCredentialsProvider<AWSCredentials> {
    private val credentials = requireNotNull(
        AWSCredentials.createAWSCredentials(
            data["access"] as String, data["secret"] as String, data["security_token"] as String,
            System.currentTimeMillis() / 1000L + 800L
        )
    )
    override fun fetchAWSCredentials(onSuccess: Consumer<AWSCredentials>, onError: Consumer<AuthException>) {
        onSuccess.accept(credentials)
    }
}

class VerifyActivity : ComponentActivity() {
    private var gate: LiveGate? = null
    private var lastFix = 0L

    private fun fail(reason: CheckFailure) {
        gate?.done?.completeExceptionally(reason)
        finish()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        window.setHideOverlayWindows(true)
        val current = LiveGate.current
        if (current == null || !current.done.isActive || savedInstanceState != null) {
            finish()
            return
        }
        gate = current
        if (!canContinue()) return
        current.done.invokeOnCompletion { runOnUiThread { if (!isFinishing) finish() } }
        setContent {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(Modifier.semantics { contentDescription = "Confirming precise location" })
            }
        }
        val data = current.input
        val office = Office(data)
        val started = SystemClock.elapsedRealtime()
        lifecycleScope.launch {
            while (current.done.isActive) {
                delay(500)
                if (!current.done.isActive || !canContinue()) return@launch
                if (SystemClock.elapsedRealtime() - (if (lastFix == 0L) started else lastFix) > 8000L) {
                    fail(CheckFailure("stale", "Location signal lost. Return to the store and try again."))
                    return@launch
                }
            }
        }
        lifecycleScope.launch {
            try {
                gps().collect { fix ->
                    if (!current.done.isActive || fix.elapsedRealtimeNanos / 1_000_000 < started) return@collect
                    requirePolicy()
                    office.validate(fix)
                    val first = lastFix == 0L
                    lastFix = fix.elapsedRealtimeNanos / 1_000_000
                    if (first) {
                        val credentials = SessionCredentials(data)
                        setContent {
                            MaterialTheme {
                                FaceLivenessDetector(
                                    sessionId = data["session"] as String,
                                    region = data["region"] as String,
                                    credentialsProvider = credentials,
                                    onComplete = {
                                        runOnUiThread {
                                            if (current.done.isActive && canContinue()) current.done.complete(true)
                                        }
                                    },
                                    onError = {
                                        runOnUiThread {
                                            fail(CheckFailure("liveness", "Live face check stopped. Try again in even light."))
                                        }
                                    }
                                )
                            }
                        }
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: CheckFailure) {
                fail(e)
            } catch (_: Exception) {
                fail(CheckFailure("unavailable", "Unable to start the live face check."))
            }
        }
    }

    // Flutter is paused behind this activity. Keep checking even if GPS stops reporting.
    private fun canContinue(): Boolean = try {
        requirePolicy()
        true
    } catch (failure: CheckFailure) {
        fail(failure)
        false
    }

    override fun onPause() {
        if (gate?.done?.isActive == true) {
            fail(CheckFailure("cancel", "Keep ShiftPin open during verification."))
        }
        super.onPause()
    }

    override fun onDestroy() {
        gate?.done?.completeExceptionally(CheckFailure("cancel", "The live face check stopped."))
        gate = null
        super.onDestroy()
    }
}
