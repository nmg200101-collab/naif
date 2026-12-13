#!/usr/bin/env python3
"""Apply screen-off policy immediately; don't ignore cellular if Wi-Fi is also available."""
from pathlib import Path
p=Path("app/src/main/java/com/smartscreen/control/InternetFirewallVpnService.kt")
def patch(s,a,b,tag):
    if s.count(a)!=1: raise RuntimeError(f"{tag}: {s.count(a)} matches")
    return s.replace(a,b,1)
s=p.read_text(encoding="utf-8")
s=patch(s,'''import android.content.Context
import android.content.Intent''',
'''import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter''',"imports")
s=patch(s,'''import android.os.Looper
import android.os.ParcelFileDescriptor''',
'''import android.os.Looper
import android.os.ParcelFileDescriptor
import android.os.PowerManager''',"power state")
s=patch(s,'''    private var observer: ConnectivityManager.NetworkCallback? = null
    private var lastPolicy: Set<String>? = null''',
'''    private var observer: ConnectivityManager.NetworkCallback? = null
    private var lastPolicy: Set<String>? = null
    private val screenStateReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent?) {
            if (!monitoring || BackgroundPolicySelection.list(this@InternetFirewallVpnService).isEmpty()) return
            when (intent?.action) {
                Intent.ACTION_SCREEN_OFF -> {
                    observedForeground = ""
                    scheduleUpdate()
                }
                Intent.ACTION_SCREEN_ON, Intent.ACTION_USER_PRESENT -> {
                    observedForeground = null
                    scheduleUpdate()
                }
            }
        }
    }''',"screen state receiver")
s=patch(s,'''        ForegroundActivitySignal.onChange = { observed ->
            handler.post {
                if (monitoring && BackgroundPolicySelection.list(this).isNotEmpty() &&
                        observedForeground != observed) {''',
'''        ForegroundActivitySignal.onChange = { observed ->
            handler.post {
                val power = getSystemService(Context.POWER_SERVICE) as PowerManager
                val confirmed = if (power.isInteractive) observed else ""
                if (monitoring && BackgroundPolicySelection.list(this).isNotEmpty() &&
                        observedForeground != confirmed) {''',"do not unrestrict while screen off")
s=patch(s,'''                    val newMatters = observed in selected
                    observedForeground = observed''',
'''                    val newMatters = confirmed in selected
                    observedForeground = confirmed''',"confirmed event only")
s=patch(s,'''        val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val cb = object : ConnectivityManager.NetworkCallback() {''',
'''        val filter = IntentFilter().apply {
            addAction(Intent.ACTION_SCREEN_OFF)
            addAction(Intent.ACTION_SCREEN_ON)
            addAction(Intent.ACTION_USER_PRESENT)
        }
        try {
            if (Build.VERSION.SDK_INT >= 33)
                registerReceiver(screenStateReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
            else
                registerReceiver(screenStateReceiver, filter)
        } catch (_: Exception) { }
        val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val cb = object : ConnectivityManager.NetworkCallback() {''',"register receiver")
s=patch(s,'''            when {
                caps.any { it.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) } -> "wifi"
                caps.any { it.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) } -> "mobile"
                else -> "none"
            }''',
'''            val wifi = caps.any { it.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) }
            val mobile = caps.any { it.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) }
            when {
                wifi && mobile -> "both"
                wifi -> "wifi"
                mobile -> "mobile"
                else -> "none"
            }''',"wifi and mobile simultaneously use union")
s=patch(s,'''if(nowTransport=="wifi") "واي فاي" else "البيانات"''',
'''when (nowTransport) {
                "wifi" -> "واي فاي"
                "mobile" -> "البيانات"
                else -> "الشبكات المتاحة"
            }''',"transport notification")
s=patch(s,'''        observer?.let { try{cm.unregisterNetworkCallback(it)}catch(_:Exception){} }
        observer=null''',
'''        observer?.let { try{cm.unregisterNetworkCallback(it)}catch(_:Exception){} }
        observer=null
        try { unregisterReceiver(screenStateReceiver) } catch (_: Exception) { }''',"unregister receiver")
p.write_text(s,encoding="utf-8")
print("Applied screen/network no-release patch.")
