#!/usr/bin/env python3
from pathlib import Path
base=Path("app/src/main/java/com/smartscreen/control")
def replace(text,a,b,what):
    count=text.count(a)
    if count!=1: raise RuntimeError(f"{what}: expected 1 found {count}")
    return text.replace(a,b,1)

vpn=base/"InternetFirewallVpnService.kt"
s=vpn.read_text(encoding="utf-8")
s=replace(s,'''        @Volatile var blockedCount = 0
        @Volatile var discardedPackets:''',
'''        @Volatile var blockedCount = 0
        // Actual, currently established VPN apps (not merely saved choices).
        @Volatile var enforcedPackages: Set<String> = emptySet()
        @Volatile var discardedPackets:''',"policy status")
s=replace(s,'''            var installed = 0
            for (pkg in target) {
                try { builder.addAllowedApplication(pkg); installed++ }
                catch (_: PackageManager.NameNotFoundException) { }
            }
            if (installed == 0)''',
'''            val accepted = LinkedHashSet<String>()
            for (pkg in target) {
                try { builder.addAllowedApplication(pkg); accepted.add(pkg) }
                catch (_: PackageManager.NameNotFoundException) { }
            }
            val installed = accepted.size
            if (installed == 0)''',"accepted packages")
s=replace(s,'''            vpnFd = fd
            lastPolicy = target
            transport = nowTransport''',
'''            vpnFd = fd
            enforcedPackages = accepted.toSet()
            lastPolicy = target
            transport = nowTransport''',"actual confirmed tunnel")
s=replace(s,'''        running = false
        blockedCount = 0
        drainThread?.interrupt()''',
'''        running = false
        blockedCount = 0
        enforcedPackages = emptySet()
        drainThread?.interrupt()''',"clear stale status")
vpn.write_text(s,encoding="utf-8")

ui=base/"MainActivity.kt"
s=ui.read_text(encoding="utf-8")
marker='''        if(!InternetFirewallVpnService.monitoring && (BackgroundPolicySelection.list(this).isNotEmpty() || FirewallSelection.list(this).isNotEmpty())) {
            addButton(c,"تشغيل خدمة الحماية",true){enableFirewallWithConsent()}
        }
'''
replacement='''        val requestedOnNetwork = if(background)
            NetworkTransportPolicy.select(InternetFirewallVpnService.transport,
                BackgroundPolicySelection.wifi(this), BackgroundPolicySelection.mobile(this))
        else
            NetworkTransportPolicy.select(InternetFirewallVpnService.transport,
                FirewallSelection.wifi(this), FirewallSelection.mobile(this))
        val activeRules = InternetFirewallVpnService.enforcedPackages
        val effectiveCount = requestedOnNetwork.count { it in activeRules }
        val requestedCount = requestedOnNetwork.size
        val accurateStatus = when {
            !InternetFirewallVpnService.running ->
                "⚠ القواعد محفوظة فقط؛ VPN غير نشط ولا يوجد حظر شبكي مؤكد."
            effectiveCount < requestedCount ->
                "⚠ القواعد المختارة: " + requestedCount + "، وفي نفق VPN فعليًا: " + effectiveCount +
                    ". قد يكون التطبيق المفتوح مستثنى في وضع الخلفية."
            else ->
                "● في نفق VPN حاليًا: " + effectiveCount + " من " + requestedCount +
                    " تطبيقات مطلوبة. الاختبار الحقيقي للاتصال لازال ضروريًا."
        }
        addText(c,accurateStatus,10.4f,
            if(!InternetFirewallVpnService.running || effectiveCount < requestedCount)
                Color.rgb(166,81,22) else teal,top=8)
        if(background)
            addText(c,"يعمل حظر الخلفية عند غياب التطبيق عن المقدمة، لكنه قد لا يقطع جميع الاتصالات القائمة فورًا. الحظر الكامل هو الخيار الأقوى إذا أردت منعه حتى أثناء استخدام التطبيق.",10.3f,muted,top=6)
        addButton(c,"خيارات VPN الدائم (اختياري)") {
            AlertDialog.Builder(this).setTitle("VPN دائم")
                .setMessage("يمكنك طلب إعادة تشغيل VPN تلقائيًا بعد إعادة تشغيل الهاتف من إعدادات VPN. انتبه: خيار حظر الاتصالات دون VPN قد يعطل الإنترنت لتطبيقات غير محظورة لأن VPN هنا انتقائي.")
                .setNegativeButton("إغلاق",null)
                .setPositiveButton("إعدادات VPN"){_,_->openSettings(Settings.ACTION_VPN_SETTINGS)}
                .show()
        }
'''+marker
s=replace(s,marker,replacement,"UI effective status")
ui.write_text(s,encoding="utf-8")

receiver=base/"Receivers.kt"
s=receiver.read_text(encoding="utf-8")
s=replace(s,'''import android.content.Intent

class ScreenAdminReceiver''',
'''import android.content.Intent
import android.net.VpnService

class ScreenAdminReceiver''',"recovery import")
s=replace(s,'''        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_TIME_CHANGED ->
                ScreenSettingsController(context).reconcileSession()
        }
''',
'''        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_TIME_CHANGED ->
                ScreenSettingsController(context).reconcileSession()
        }
        if (intent.action == Intent.ACTION_BOOT_COMPLETED &&
            (FirewallSelection.list(context).isNotEmpty() ||
                BackgroundPolicySelection.list(context).isNotEmpty()) &&
            VpnService.prepare(context) == null) {
            try {
                context.startForegroundService(
                    Intent(context, InternetFirewallVpnService::class.java).apply {
                        action = InternetFirewallVpnService.ACTION_APPLY
                    })
            } catch (_: Exception) { /* Android/OEM may restrict boot-time services. */ }
        }
''',"boot recovery")
receiver.write_text(s,encoding="utf-8")

t=Path("app/src/test/java/com/smartscreen/control/NetworkTargetRulesTest.kt")
s=t.read_text(encoding="utf-8")
key='''    @Test fun backgroundOnlyAllowsOneForegroundAppWhenKnown() {'''
s=replace(s,key,'''    @Test fun selectedAppsAreAllBlockedWhileDifferentAppIsForeground() {
        val selected = setOf("first.app","second.app","third.app")
        assertEquals(selected,NetworkTargetRules.compute(emptySet(),selected,"launcher.app"))
    }
    @Test fun completeBlocksRemainInEffectForForegroundApps() {
        val selected = setOf("first.app","second.app","third.app")
        assertEquals(selected,NetworkTargetRules.compute(selected,selected,"first.app"))
    }
'''+key,"regression tests")
t.write_text(s,encoding="utf-8")

g=Path("app/build.gradle.kts")
s=g.read_text(encoding="utf-8")
s=replace(s,'versionCode = 18','versionCode = 19',"version code")
s=replace(s,'versionName = "1.8.0"','versionName = "1.9.0"',"version name")
g.write_text(s,encoding="utf-8")
print("V1.9 VPN rule audit and boot recovery patch applied")
