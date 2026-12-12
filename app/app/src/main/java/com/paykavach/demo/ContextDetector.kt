package com.paykavach.demo

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.telephony.TelephonyCallback
import android.telephony.TelephonyManager
import androidx.core.content.ContextCompat

data class UpiIntentData(
    val payeeVpa: String,
    val payeeName: String,
    val amount: Double,
    val isCollect: Boolean = false
)

object ContextDetector {
    private val REMOTE_ACCESS_PACKAGES = listOf(
        "com.teamviewer.teamviewer.market.mobile",
        "com.anydesk.anydeskandroid",
        "com.rustdesk.rustdesk",
        "com.paykavach.scamremote.dummy"
    )

    fun isOnActiveCall(context: Context): Boolean {
        val granted = ContextCompat.checkSelfPermission(
            context, Manifest.permission.READ_PHONE_STATE
        ) == PackageManager.PERMISSION_GRANTED
        if (!granted) return false
        val tm = context.getSystemService(Context.TELEPHONY_SERVICE) as TelephonyManager
        @Suppress("DEPRECATION")
        return tm.callState != TelephonyManager.CALL_STATE_IDLE
    }

    fun registerCallListener(context: Context, onCallStateChanged: (Boolean) -> Unit): Any? {
        val granted = ContextCompat.checkSelfPermission(
            context, Manifest.permission.READ_PHONE_STATE
        ) == PackageManager.PERMISSION_GRANTED
        if (!granted) return null

        val tm = context.getSystemService(Context.TELEPHONY_SERVICE) as TelephonyManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val cb = object : TelephonyCallback(), TelephonyCallback.CallStateListener {
                override fun onCallStateChanged(state: Int) {
                    onCallStateChanged(state != TelephonyManager.CALL_STATE_IDLE)
                }
            }
            tm.registerTelephonyCallback(context.mainExecutor, cb)
            return cb
        }
        return null
    }

    fun isRemoteAccessAppInstalled(context: Context): Boolean {
        val pm = context.packageManager
        return REMOTE_ACCESS_PACKAGES.any { pkg ->
            try {
                pm.getPackageInfo(pkg, 0)
                true
            } catch (_: PackageManager.NameNotFoundException) {
                false
            }
        }
    }

    fun parseUpiUri(raw: String): UpiIntentData? {
        val uri = Uri.parse(raw)
        if (uri.scheme != "upi") return null
        val pa = uri.getQueryParameter("pa") ?: return null
        val pn = uri.getQueryParameter("pn") ?: pa
        val am = uri.getQueryParameter("am")?.toDoubleOrNull() ?: 0.0
        return UpiIntentData(payeeVpa = pa, payeeName = pn, amount = am, isCollect = false)
    }
}
