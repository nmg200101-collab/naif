#!/usr/bin/env python3
from pathlib import Path

root=Path("app/src/main/java/com/smartscreen/control")
main=root/"MainActivity.kt"
vpn=root/"InternetFirewallVpnService.kt"
tracker=root/"ForegroundAppTracker.kt"

def one(src,old,new,where):
    count=src.count(old)
    if count != 1: raise RuntimeError(f"{where}: expected exactly one occurrence, found {count}: {old[:100]!r}")
    return src.replace(old,new,1)

s=main.read_text(encoding="utf-8")
s=one(s,'"internet" to listOf("الأقسام", "حظر الخلفية", "حظر الإنترنت", "الاستهلاك")',
        '"internet" to listOf("حظر الخلفية", "حظر الإنترنت", "الاستهلاك")',"internet tabs")
s=one(s,
'''        when (tab) {
            0 -> renderInternetHomeV14()
            1 -> renderInternetPolicyV14(background = true)
            2 -> renderInternetPolicyV14(background = false)
            3 -> renderInternetUsageDetails()''',
'''        when (tab) {
            0 -> renderInternetPolicyV14(background = true)
            1 -> renderInternetPolicyV14(background = false)
            2 -> renderInternetUsageDetails()''',"internet tab dispatch")
s=one(s,'    private var lastSectionKey: String? = null',
      '    private var lastSectionKey: String? = null\n    private var renderedToolbarTool: String? = null',"toolbar state")
s=one(s,
'''        toolbar.removeAllViews()
        tools.chunked(4).forEachIndexed''',
'''        if (renderedToolbarTool != selectedTool) {
        toolbar.removeAllViews()
        tools.chunked(4).forEachIndexed''',"reuse toolbar")
s=one(s,
'''        sectionTitle.text = if (unlocked) headings[selectedTool] else "فتح التطبيق بالنمط"''',
'''        renderedToolbarTool = selectedTool
        }
        sectionTitle.text = if (unlocked) headings[selectedTool] else "فتح التطبيق بالنمط"''',"close toolbar condition")
s=one(s,'    private var usageLoading = false',
'''    private var usageLoading = false
    // Package-manager queries and label decoding must not run on every chip tap.
    private val cachedInternetApps by lazy(LazyThreadSafetyMode.NONE) { installedApps() }
    private val cachedInternetLabels by lazy(LazyThreadSafetyMode.NONE) {
        val pm = packageManager
        cachedInternetApps.associate { it.packageName to it.loadLabel(pm).toString() }
    }''',"cached app index")
s=one(s,
'''        return installedApps().sortedWith(compareByDescending<ApplicationInfo> {snap?.get(it.uid)?.total ?: -1L}
            .thenBy { it.loadLabel(pm).toString().lowercase(java.util.Locale.getDefault()) })''',
'''        return cachedInternetApps.sortedWith(compareByDescending<ApplicationInfo> { snap?.get(it.uid)?.total ?: -1L }
            .thenBy { cachedInternetLabels[it.packageName].orEmpty().lowercase(java.util.Locale.getDefault()) })''',"cached usage sort")
start=s.index("    private fun renderInternetPolicyV14(background: Boolean) {")
end=s.index("    private fun applyInternetPolicyV14(background:Boolean",start)
block=s[start:end]
block=block.replace("it.loadLabel(pm).toString().contains(filter,true)",
                    "cachedInternetLabels[it.packageName].orEmpty().contains(filter,true)")
block=block.replace("app.loadLabel(pm).toString()", "cachedInternetLabels[app.packageName].orEmpty()")
block=block.replace('app.loadLabel(pm)', 'cachedInternetLabels[app.packageName].orEmpty()')
s=s[:start]+block+s[end:]
s=one(s,'versionName = "1.4.0"','versionName = "1.4.0"',"main noop") if False else s
main.write_text(s,encoding="utf-8")

s=vpn.read_text(encoding="utf-8")
s=one(s,'    private val handler = Handler(Looper.getMainLooper())',
'''    private val handler = Handler(Looper.getMainLooper())
    // VPN interface changes are expensive; keep them off the UI thread.
    private val tunnelWorker = Executors.newSingleThreadExecutor()
    private val tunnelLock = Any()''',"vpn executor")
s=one(s,'    private val recompute = Runnable { updateTunnel() }',
'''    private val recompute = Runnable {
        if (monitoring && !tunnelWorker.isShutdown) {
            try { tunnelWorker.execute { updateTunnel() } } catch (_: java.util.concurrent.RejectedExecutionException) {}
        }
    }''',"vpn coalesced work")
s=one(s,'    private var observedForeground: String? = null',
      '    @Volatile private var observedForeground: String? = null',"foreground memory")
s=one(s,'''                            observedForeground = observed
                            scheduleUpdate()''',
'''                            if (observedForeground != observed) {
                                observedForeground = observed
                                scheduleUpdate()
                            }''',"foreground change only")
s=one(s,'            handler.postDelayed(this, 2500L)',
      '            handler.postDelayed(this, 1250L)',"foreground poll rate")
s=one(s,'        handler.postDelayed(recompute, 500L)',
      '        handler.postDelayed(recompute, 180L)',"vpn debounce")
s=one(s,'''            stopSelf()
            return START_NOT_STICKY
        }
        if (VpnService.prepare(this) != null)''',
'''            monitoring = false
            stopSelf()
            return START_NOT_STICKY
        }
        if (VpnService.prepare(this) != null)''',"service stop")
s=one(s,'    private fun updateTunnel() {\n        if (!monitoring',
      '    private fun updateTunnel() {\n        synchronized(tunnelLock) {\n        if (!monitoring',"vpn synchronization begin")
s=one(s,'''        lastPolicy = target
        if (target.isEmpty()) {
            updateNotification''',
'''        if (target.isEmpty()) {
            lastPolicy = target
            updateNotification''',"successful empty target")
s=one(s,'''            vpnFd = fd
            running = true''',
'''            vpnFd = fd
            lastPolicy = target
            running = true''',"policy commit on success")
s=one(s,'''        } catch (_: Exception) {
            closeTunnel()
            updateNotification("فشل تفعيل الحظر؛ راجع صلاحيات VPN")
        }
    }
    private fun closeTunnel()''',
'''        } catch (_: Exception) {
            closeTunnel()
            lastPolicy = null
            updateNotification("فشل تفعيل الحظر؛ راجع صلاحيات VPN")
        }
        }
    }
    private fun closeTunnel()''',"VPN exception and sync end")
s=one(s,
'''    override fun onRevoke() { monitoring=false; closeTunnel(); stopSelf(); super.onRevoke() }''',
'''    override fun onRevoke() {
        monitoring=false
        handler.removeCallbacks(recompute)
        tunnelWorker.shutdownNow()
        synchronized(tunnelLock) { closeTunnel() }
        stopSelf()
        super.onRevoke()
    }''',"revoke")
s=one(s,
'''        usageWorker.shutdownNow()
        val cm =''',
'''        usageWorker.shutdownNow()
        tunnelWorker.shutdownNow()
        val cm =''',"executor teardown")
s=one(s,
'''        closeTunnel()
        lastPolicy=null
        transport="none"''',
'''        synchronized(tunnelLock) {
            closeTunnel()
            lastPolicy=null
            transport="none"
        }''',"synced shutdown")
vpn.write_text(s,encoding="utf-8")

s=tracker.read_text(encoding="utf-8")
s=one(s,'import android.content.Context',
      'import android.content.Context\nimport android.os.PowerManager\nimport android.os.Build',"tracker imports")
start=s.index("internal class ForegroundAppTracker {")
s=s[:start]+'''internal class ForegroundAppTracker {
    private var lastObservedPackage: String? = null
    private var lastChecked = 0L
    private var lastTransition = 0L

    fun current(context: Context): String? {
        if (!AppNetworkUsage.hasAccess(context)) {
            lastObservedPackage = null
            lastChecked = 0L
            lastTransition = 0L
            return null
        }
        // When the screen is not interactive, none of the selected apps is
        // being actively used in the foreground. Empty (not null) means all
        // background-only restrictions apply; null always means fail-open.
        val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
        if (!power.isInteractive) return ""
        val now = System.currentTimeMillis()
        val from = if (lastChecked == 0L) now - 30 * 60 * 1000L
                   else (lastChecked - 1500L).coerceAtLeast(now - 5 * 60 * 1000L)
        return try {
            val manager = context.getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager
            val events = manager.queryEvents(from, now) ?: return null
            val item = UsageEvents.Event()
            var active = lastObservedPackage
            var transition = lastTransition
            while (events.hasNextEvent()) {
                events.getNextEvent(item)
                if (item.timeStamp < transition) continue
                val resumed = item.eventType == UsageEvents.Event.MOVE_TO_FOREGROUND ||
                    (Build.VERSION.SDK_INT >= 29 && item.eventType == UsageEvents.Event.ACTIVITY_RESUMED)
                val paused = item.eventType == UsageEvents.Event.MOVE_TO_BACKGROUND ||
                    (Build.VERSION.SDK_INT >= 29 && item.eventType == UsageEvents.Event.ACTIVITY_PAUSED)
                if (resumed) {
                    transition = item.timeStamp
                    active = item.packageName
                } else if (paused && item.packageName == active) {
                    transition = item.timeStamp
                    active = null
                }
            }
            lastChecked = now
            lastTransition = transition
            lastObservedPackage = active
            active
        } catch (_: Exception) {
            lastObservedPackage = null
            lastChecked = 0L
            lastTransition = 0L
            null
        }
    }
}
'''
tracker.write_text(s,encoding="utf-8")

test=Path("app/src/test/java/com/smartscreen/control/NetworkTargetRulesTest.kt")
t=test.read_text(encoding="utf-8")
marker='    @Test fun unavailableObservationDoesNotBlockBackgroundAppsByMistake() {'
t=one(t,marker,'''    @Test fun screenOffMeansAllBackgroundRestrictionsApply() {
        assertEquals(setOf("video.app", "mail.app"),
            NetworkTargetRules.compute(emptySet(), setOf("video.app", "mail.app"), ""))
    }
    @Test fun completeBanRemainsActiveIfForegroundUnknown() {
        assertEquals(setOf("blocked.app"),
            NetworkTargetRules.compute(setOf("blocked.app"), setOf("chat.app"), null))
    }
'''+marker,"VPN policy unit tests")
test.write_text(t,encoding="utf-8")
g=Path("app/build.gradle.kts")
v=g.read_text(encoding="utf-8")
v=one(v,'versionCode = 14','versionCode = 15',"version code")
v=one(v,'versionName = "1.4.0"','versionName = "1.5.0"',"version name")
g.write_text(v,encoding="utf-8")
print("v1.5.0: three internet tabs, cached app index, worker VPN tunnel, foreground transition tracking, unit tests")
