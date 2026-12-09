#!/usr/bin/env python3
from pathlib import Path
root=Path("app/src/main/java/com/smartscreen/control")
vpn=root/"InternetFirewallVpnService.kt"
track=root/"ForegroundAppTracker.kt"
ui=root/"MainActivity.kt"

def change(text,old,new,section):
    n=text.count(old)
    if n!=1: raise RuntimeError(f"{section}: expected one match, got {n} ({old[:70]!r})")
    return text.replace(old,new,1)

s=track.read_text(encoding="utf-8")
s=change(s,
'''        val now = System.currentTimeMillis()
        val from = if (lastChecked == 0L)''',
'''        // Fast foreground updates are optional and use package identities only.
        if (ForegroundActivitySignal.connected && ForegroundActivitySignal.activePackage != null)
            return ForegroundActivitySignal.activePackage
        val now = System.currentTimeMillis()
        val from = if (lastChecked == 0L)''',"foreground signal")
s=change(s,
'''                    active = null
                }
            }
            lastChecked = now''',
'''                    // Confirmed pause is a known no-foreground state.
                    // Null is reserved for unknown, which suspends background rules.
                    active = ""
                }
            }
            lastChecked = now''',"known paused state")
track.write_text(s,encoding="utf-8")

signal = '''package com.smartscreen.control

import android.accessibilityservice.AccessibilityService
import android.view.accessibility.AccessibilityEvent

/** Optional Android service: package changes only, no screen content. */
internal object ForegroundActivitySignal {
    @Volatile var connected: Boolean = false
        private set
    @Volatile var activePackage: String? = null
        private set
    @Volatile var onChange: ((String?) -> Unit)? = null
    fun activated() { connected = true }
    fun changed(pkg: String?) {
        if (pkg.isNullOrBlank() || activePackage == pkg) return
        activePackage = pkg
        onChange?.invoke(pkg)
    }
    fun disconnected() {
        connected = false
        activePackage = null
        onChange?.invoke(null)
    }
}

class ForegroundDetectionService : AccessibilityService() {
    override fun onServiceConnected() {
        super.onServiceConnected()
        ForegroundActivitySignal.activated()
    }
    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.eventType == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED)
            ForegroundActivitySignal.changed(event.packageName?.toString())
    }
    override fun onInterrupt() = ForegroundActivitySignal.disconnected()
    override fun onDestroy() {
        ForegroundActivitySignal.disconnected()
        super.onDestroy()
    }
}
'''
(root/"ForegroundDetectionService.kt").write_text(signal,encoding="utf-8")

s=vpn.read_text(encoding="utf-8")
s=change(s,'''    override fun onCreate() {
        super.onCreate()
        val cm =''',
'''    override fun onCreate() {
        super.onCreate()
        ForegroundActivitySignal.onChange = { observed ->
            handler.post {
                if (monitoring && BackgroundPolicySelection.list(this).isNotEmpty() &&
                        observedForeground != observed) {
                    observedForeground = observed
                    scheduleUpdate()
                }
            }
        }
        val cm =''',"foreground update callback")
s=change(s,"            handler.postDelayed(this, 1250L)","            handler.postDelayed(this, 650L)","poll rate")
s=change(s,"handler.postDelayed(recompute, 180L)","handler.postDelayed(recompute, 110L)","update debounce")
s=change(s,'''        val target = NetworkTargetRules.compute(fullBlocked, backgroundRestricted, foreground)
        if (lastPolicy == target && transport == nowTransport) return
        closeTunnel()
        blockedCount = 0
        transport = nowTransport
        if (target.isEmpty()) {
            lastPolicy = target''',
'''        val target = NetworkTargetRules.compute(fullBlocked, backgroundRestricted, foreground) - packageName
        if (lastPolicy == target && transport == nowTransport) return
        if (target.isEmpty()) {
            closeTunnel()
            transport = nowTransport
            lastPolicy = target''',"seamless policy preparation")
s=change(s,'''                .setSession("التحكم الذكي · حظر التطبيقات")
                .setMtu(1500)''',
'''                .setSession("التحكم الذكي · حظر التطبيقات")
                .setBlocking(true)
                .setMtu(1500)''',"blocking tun drain")
s=change(s,'''            vpnFd = fd
            lastPolicy = target
            running = true
            blockedCount = installed
            drainThread = thread(name="smart-control-vpn-discard", isDaemon=true) {''',
'''            // Seamless handover: establish replacement before closing old fd.
            val previousFd = vpnFd
            val previousDrain = drainThread
            vpnFd = fd
            lastPolicy = target
            transport = nowTransport
            running = true
            blockedCount = installed
            drainThread = thread(name="smart-control-vpn-discard", isDaemon=true) {''',"VPN handover")
s=change(s,'''            updateNotification("حظر $installed تطبيقات''',
'''            previousDrain?.interrupt()
            try { previousFd?.close() } catch (_: Exception) {}
            updateNotification("حظر $installed تطبيقات''',"handover close old")
s=change(s,'''        } catch (_: Exception) {
            closeTunnel()
            lastPolicy = null
            updateNotification("فشل تفعيل الحظر؛ راجع صلاحيات VPN")''',
'''        } catch (_: Exception) {
            if (vpnFd == null) { running = false; blockedCount = 0 }
            updateNotification("فشل تحديث الحظر؛ احتُفظ بالاتصال السابق إن كان نشطًا")''',"handover failure")
s=change(s,'''        monitoring=false
        handler.removeCallbacks(recompute)
        tunnelWorker.shutdownNow()
        synchronized(tunnelLock)''',
'''        monitoring=false
        ForegroundActivitySignal.onChange = null
        handler.removeCallbacks(recompute)
        tunnelWorker.shutdownNow()
        synchronized(tunnelLock)''',"revoke detach")
s=change(s,'''        monitoring=false
        handler.removeCallbacks(recompute)
        handler.removeCallbacks(foregroundPoll)''',
'''        monitoring=false
        ForegroundActivitySignal.onChange = null
        handler.removeCallbacks(recompute)
        handler.removeCallbacks(foregroundPoll)''',"destroy detach")
vpn.write_text(s,encoding="utf-8")

s=ui.read_text(encoding="utf-8")
needle='''        if(background && !AppNetworkUsage.hasAccess(this)) {
            addText(c,"لم يُمنح إذن معرفة التطبيق المفتوح؛ لن تُفرض قيود الخلفية قبل منحه.",11f,Color.rgb(164,87,13),true,top=8)
            addButton(c,"منح إذن الاستخدام",true){openSettings(Settings.ACTION_USAGE_ACCESS_SETTINGS)}
        }
'''
replacement=needle+'''        if (background) {
            addText(c,
                if (ForegroundActivitySignal.connected)
                    "● رصد تغيير التطبيق السريع مفعّل بإذن المستخدم."
                else
                    "اختياري: فعّل مراقبة التطبيق المفتوح لتحسين سرعة حظر الخلفية. لا نقرأ محتوى الشاشة.",
                11f, if(ForegroundActivitySignal.connected) teal else muted, top=7)
            if (!ForegroundActivitySignal.connected)
                addButton(c,"إعدادات مراقبة التطبيقات (اختياري)") {
                    openSettings(Settings.ACTION_ACCESSIBILITY_SETTINGS)
                }
        }
'''
s=change(s,needle,replacement,"user consent dashboard")
ui.write_text(s,encoding="utf-8")

manifest=Path("app/src/main/AndroidManifest.xml")
s=manifest.read_text(encoding="utf-8")
s=change(s,'''        <service android:name=".InternetFirewallVpnService"''',
'''        <service android:name=".ForegroundDetectionService"
            android:permission="android.permission.BIND_ACCESSIBILITY_SERVICE"
            android:exported="true"
            android:label="التحكم الذكي - مراقبة التطبيق المفتوح">
            <intent-filter>
                <action android:name="android.accessibilityservice.AccessibilityService" />
            </intent-filter>
            <meta-data android:name="android.accessibilityservice"
                android:resource="@xml/foreground_monitor" />
        </service>
        <service android:name=".InternetFirewallVpnService"''',"accessibility manifest")
manifest.write_text(s,encoding="utf-8")
Path("app/src/main/res/xml/foreground_monitor.xml").write_text('''<?xml version="1.0" encoding="utf-8"?>
<accessibility-service xmlns:android="http://schemas.android.com/apk/res/android"
    android:accessibilityEventTypes="typeWindowStateChanged"
    android:accessibilityFeedbackType="feedbackGeneric"
    android:notificationTimeout="0"
    android:canRetrieveWindowContent="false"
    android:description="@string/foreground_accessibility_description" />
''',encoding="utf-8")
Path("app/src/main/res/values/foreground_accessibility_strings.xml").write_text('''<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="foreground_accessibility_description">مراقبة اختيارية لتغيير التطبيق المفتوح فقط لتحسين سرعة حظر الإنترنت بالخلفية. لا يقرأ نصوص الشاشة ولا يرفع بياناتك.</string>
</resources>
''',encoding="utf-8")
g=Path("app/build.gradle.kts")
s=g.read_text(encoding="utf-8")
s=change(s,'versionCode = 15','versionCode = 16',"versionCode")
s=change(s,'versionName = "1.5.0"','versionName = "1.6.0"',"versionName")
g.write_text(s,encoding="utf-8")
tests=Path("app/src/test/java/com/smartscreen/control/NetworkTargetRulesTest.kt")
s=tests.read_text(encoding="utf-8")
marker='    @Test fun unavailableObservationDoesNotBlockBackgroundAppsByMistake() {'
s=change(s,marker,'''    @Test fun confirmedNoForegroundAppBlocksAllSelectedBackgroundApps() {
        assertEquals(setOf("video.app","mail.app"),
            NetworkTargetRules.compute(emptySet(),setOf("video.app","mail.app"),""))
    }
    @Test fun backgroundOnlyAllowsOneForegroundAppWhenKnown() {
        assertEquals(setOf("video.app"),
            NetworkTargetRules.compute(emptySet(),setOf("video.app","mail.app"),"mail.app"))
    }
'''+marker,"behavioral policy tests")
tests.write_text(s,encoding="utf-8")
print("V1.6: optional foreground signal; fixed paused unknown; seamless VPN handover; blocking TUN; tests")
