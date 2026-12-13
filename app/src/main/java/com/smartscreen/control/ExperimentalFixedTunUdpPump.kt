package com.smartscreen.control

import android.content.Context
import android.net.VpnService
import android.os.ParcelFileDescriptor
import java.io.FileInputStream
import java.io.FileOutputStream
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import kotlin.concurrent.thread

/**
 * DEVELOPMENT ONLY: bounded UDP path for a future fixed-app-list TUN VPN.
 *
 * DO NOT start this in the installed app: TCP, ICMP, IPv6 extension headers,
 * session multiplexing, DNS edge cases and Android-device network testing
 * are not implemented. Non-UDP/non-owned traffic is always DROPPED, never
 * allowed to bypass the VPN. The caller owns VPN establishment; this class
 * owns the supplied TUN file descriptor and closes it on stop().
 *
 * The system's VpnService builder must include the complete set of targeted
 * apps before starting, and must remain stable on foreground transitions.
 */
internal class ExperimentalFixedTunUdpPump(
    private val context: Context,
    private val service: VpnService,
    private val tun: ParcelFileDescriptor,
    initial: PacketPolicySnapshot
) {
    private val active = AtomicBoolean(false)
    private val currentPolicy = AtomicReference(initial)
    private val writes = Any()
    // All TUN writes share one wrapper. Creating/closing a wrapper for every
    // packet risks closing the same underlying file descriptor unexpectedly.
    private val tunOutput = FileOutputStream(tun.fileDescriptor)

    // Bounded queue: saturating under network load drops packets rather
    // than freezing the Android UI or growing memory without bounds.
    private val workers = ThreadPoolExecutor(
        2, 4, 20L, TimeUnit.SECONDS,
        ArrayBlockingQueue<Runnable>(64),
        { job -> Thread(job, "smart-control-udp-prototype").apply { isDaemon = true } },
        ThreadPoolExecutor.DiscardPolicy()
    )
    private var reader: Thread? = null

    /** Foreground changes update only policy in memory, not VPN Builder. */
    fun updatePolicy(next: PacketPolicySnapshot) {
        currentPolicy.set(next)
    }

    fun start() {
        if (!active.compareAndSet(false, true)) return
        reader = thread(name="smart-control-tun-prototype", isDaemon=true) {
            try {
                FileInputStream(tun.fileDescriptor).use { input ->
                    val bytes = ByteArray(32768)
                    while (active.get()) {
                        val size = input.read(bytes)
                        if (size <= 0) break
                        val request = UdpTunPacketCodec.parseOutgoing(bytes, size) ?: continue
                        // UID is only observable to an active VpnService on
                        // Android API29+ and may legitimately be unknown.
                        val owner = PacketOwnerResolver.resolve(context, request.flow) ?: continue
                        if (currentPolicy.get().decision(owner) == PacketVerdict.DROP) continue
                        try {
                            workers.execute {
                                if (!active.get()) return@execute
                                val relay = UdpProtectedRelay(
                                    protect = { socket -> service.protect(socket) },
                                    allowedNow = {
                                        active.get() &&
                                            currentPolicy.get().decision(owner) == PacketVerdict.FORWARD
                                    },
                                    readTimeoutMillis = 1000
                                )
                                val reply = relay.roundTrip(request) ?: return@execute
                                if (!active.get() ||
                                    currentPolicy.get().decision(owner) != PacketVerdict.FORWARD)
                                    return@execute
                                synchronized(writes) {
                                    if (active.get() &&
                                        currentPolicy.get().decision(owner) == PacketVerdict.FORWARD) {
                                        // A reply enters the TUN only if the
                                        // app is STILL authorized.
                                        tunOutput.write(reply)
                                    }
                                }
                            }
                        } catch (_: java.util.concurrent.RejectedExecutionException) {
                            // Overload is dropped by design.
                        }
                    }
                }
            } catch (_: Exception) {
                // A real service must transition to FAIL/CLOSED and report
                // a diagnostic when the tunnel is lost. Not production.
            } finally {
                stop()
            }
        }
    }

    fun stop() {
        if (!active.getAndSet(false)) return
        workers.shutdownNow()
        try { tun.close() } catch (_: Exception) { }
    }
}

/** Immutable snapshot permits immediate foreground policy changes without
 * tearing down the TUN. Shared UIDs may represent multiple packages, so the
 * future controller must combine all rules for packages with the same UID.
 */
internal data class PacketPolicySnapshot(
    val fullBlockedUids: Set<Int>,
    val backgroundBlockedUids: Set<Int>,
    val confirmedForegroundUid: Int?
) {
    fun decision(uid: Int?): PacketVerdict =
        PacketRoutePolicy.decide(
            uid, fullBlockedUids, backgroundBlockedUids, confirmedForegroundUid
        )
}
