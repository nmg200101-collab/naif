#!/usr/bin/env python3
"""Repair detectable VPN tunnel lifecycle races. This DOES NOT prove background-only enforcement on a phone."""
from pathlib import Path
root=Path("app/src/main/java/com/smartscreen/control")
svc=root/"InternetFirewallVpnService.kt"
def replace(s,before,after,reason):
    count=s.count(before)
    if count!=1: raise RuntimeError(f"{reason}: expected unique text, found {count}")
    return s.replace(before,after,1)

s=svc.read_text(encoding="utf-8")
s=replace(s,'import java.util.concurrent.Executors',
'''import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean''',"atomic import")
s=replace(s,
'''    private val recompute = Runnable {
        if (monitoring && !tunnelWorker.isShutdown) {
            try { tunnelWorker.execute { updateTunnel() } } catch (_: java.util.concurrent.RejectedExecutionException) {}
        }
    }''',
'''    // Android network callbacks may flood updates. Keep at most one worker
    // active, plus one pending recompute, instead of queueing stale VPN builds.
    private val updatePending = AtomicBoolean(false)
    private val updateInFlight = AtomicBoolean(false)
    private val recompute = Runnable {
        if (monitoring && !tunnelWorker.isShutdown) {
            updatePending.set(true)
            if (updateInFlight.compareAndSet(false, true)) {
                try {
                    tunnelWorker.execute {
                        try {
                            while (monitoring && updatePending.getAndSet(false)) updateTunnel()
                        } finally {
                            updateInFlight.set(false)
                            if (monitoring && updatePending.get()) handler.post { scheduleUpdate() }
                        }
                    }
                } catch (_: java.util.concurrent.RejectedExecutionException) {
                    updateInFlight.set(false)
                }
            }
        }
    }''',"coalesce worker")
s=replace(s,
'''        if (lastPolicy == target && transport == nowTransport) return
        if (target.isEmpty()) {''',
'''        // A VPN tunnel routes the SAME selected apps on both underlying
        // networks. Rebuilding it just because Wi-Fi became mobile can expose
        // traffic. Reuse the existing fd when the effective app set is equal.
        if (!VpnPolicyLifecycle.mustRecreate(target, lastPolicy,
                running && vpnFd != null)) {
            transport = nowTransport
            return
        }
        if (target.isEmpty()) {''',"rebuild decision and stable transport")
s=replace(s,
'''            val fd = builder.establish() ?: run {
                updateNotification("تعذر إنشاء واجهة VPN")
                return
            }''',
'''            val fd = builder.establish() ?: run {
                updateNotification("تعذر إنشاء واجهة VPN؛ لا يمكن تأكيد الحظر")
                // Missing TUN must be retried, not treated as current policy.
                scheduleRecovery()
                return
            }''',"establish failure retry")
s=replace(s,
'''            drainThread = thread(name="smart-control-vpn-discard", isDaemon=true) {
                try {
                    FileInputStream(fd.fileDescriptor).use { input ->
                        val bytes = ByteArray(16384)
                        while (!Thread.currentThread().isInterrupted) {
                            val size = input.read(bytes)
                            if (size <= 0) break
                            discardedPackets++
                        }
                    }
                } catch (_: Exception) { }
            }''',
'''            drainThread = thread(name="smart-control-vpn-discard", isDaemon=true) {
                try {
                    FileInputStream(fd.fileDescriptor).use { input ->
                        val bytes = ByteArray(16384)
                        while (!Thread.currentThread().isInterrupted) {
                            val size = input.read(bytes)
                            if (size <= 0) break
                            discardedPackets++
                        }
                    }
                } catch (_: Exception) {
                    // A dead TUN reader cannot be reported as protection.
                } finally {
                    // Only the currently selected TUN may trigger recovery;
                    // replaced interfaces close normally after handover.
                    handler.post {
                        if (monitoring && vpnFd === fd) {
                            synchronized(tunnelLock) {
                                if (monitoring && vpnFd === fd) {
                                    closeTunnel()
                                    lastPolicy = null
                                }
                            }
                            updateNotification("نفق VPN انقطع؛ الحظر غير مؤكّد حتى إعادة الاتصال")
                            scheduleRecovery()
                        }
                    }
                }
            }''',"unexpected tun reader termination")
s=replace(s,
'''        } catch (_: Exception) {
            if (vpnFd == null) { running = false; blockedCount = 0 }
            updateNotification("فشل تحديث الحظر؛ احتُفظ بالاتصال السابق إن كان نشطًا")
        }''',
'''        } catch (_: Exception) {
            if (vpnFd == null) {
                running = false
                blockedCount = 0
                enforcedPackages = emptySet()
            }
            updateNotification("فشل تحديث الحظر؛ لا يمكن تأكيد تطبيق القواعد الجديدة")
            scheduleRecovery()
        }''',"retry after failures")
s=replace(s,
'''    private fun closeTunnel() {
        running = false''',
'''    private var recoveryAttempt = 0
    private fun scheduleRecovery() {
        if (!monitoring || tunnelWorker.isShutdown) return
        val shift = recoveryAttempt.coerceIn(0, 6)
        recoveryAttempt = (recoveryAttempt + 1).coerceAtMost(6)
        val delay = (500L shl shift).coerceAtMost(30_000L)
        handler.postDelayed(recompute, delay)
    }
    private fun closeTunnel() {
        running = false''',"bounded reconnect")
s=replace(s,
'''            running = true
            blockedCount = installed
            drainThread''',
'''            running = true
            recoveryAttempt = 0
            blockedCount = installed
            drainThread''',"reset backoff when active")
s=replace(s,
'''        tunnelWorker.shutdownNow()
        synchronized(tunnelLock) { closeTunnel() }''',
'''        tunnelWorker.shutdownNow()
        synchronized(tunnelLock) {
            closeTunnel()
            lastPolicy = null
        }''',"reset revoked state")
svc.write_text(s,encoding="utf-8")

state=root/"VpnPolicyLifecycle.kt"
state.write_text('''package com.smartscreen.control

/**
 * Rebuilding Android VpnService only when the app allowlist really changed
 * reduces disruptive tunnel handovers. This helper does NOT turn background
 * monitoring into packet-level enforcement.
 */
internal object VpnPolicyLifecycle {
    fun mustRecreate(requested: Set<String>, previouslyApplied: Set<String>?, liveTun: Boolean): Boolean {
        if (requested.isEmpty()) return liveTun
        return !liveTun || requested != previouslyApplied
    }
}
''',encoding="utf-8")
test=Path("app/src/test/java/com/smartscreen/control/VpnPolicyLifecycleTest.kt")
test.write_text('''package com.smartscreen.control

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class VpnPolicyLifecycleTest {
    @Test fun unchangedAppSetDoesNotRebuildOnTransportHandover() {
        val selected = setOf("a.app","b.app")
        assertFalse(VpnPolicyLifecycle.mustRecreate(selected,selected,true))
    }
    @Test fun missingTunnelIsAlwaysRecreatedEvenWithSamePolicy() {
        val selected = setOf("a.app")
        assertTrue(VpnPolicyLifecycle.mustRecreate(selected,selected,false))
    }
    @Test fun changedSelectionNeedsNewRoute() {
        assertTrue(VpnPolicyLifecycle.mustRecreate(setOf("a.app","b.app"),setOf("a.app"),true))
    }
    @Test fun emptySelectionDisconnectsExistingTunnel() {
        assertTrue(VpnPolicyLifecycle.mustRecreate(emptySet(),setOf("a.app"),true))
    }
    @Test fun emptySelectionDoesNotReconnect() {
        assertFalse(VpnPolicyLifecycle.mustRecreate(emptySet(),emptySet(),false))
    }
}
''',encoding="utf-8")
print("Applied no-release VPN lifecycle fix and added 5 unit tests.")
