package com.smartscreen.control

import java.net.InetAddress
import java.net.InetSocketAddress

/**
 * Pure IPv4/IPv6 outgoing tuple parser for the proposed STATIC TUN engine.
 * Not wired to the legacy VPN: routing traffic requires a separate TCP/UDP
 * forwarding implementation and real Android connectivity tests.
 * Unsupported, fragmented and malformed packets must be fail-closed.
 */
internal data class PacketFlow(
    val ipVersion: Int,
    val protocol: Int,
    val local: InetSocketAddress,
    val remote: InetSocketAddress
)
internal object PacketFlowInspector {
    private fun u8(b: ByteArray, i: Int) = b[i].toInt() and 255
    private fun u16(b: ByteArray, i: Int) = (u8(b,i) shl 8) or u8(b,i+1)
    fun outgoing(b: ByteArray, size: Int = b.size): PacketFlow? {
        if (size <= 0 || size > b.size) return null
        val version = u8(b,0) ushr 4
        val protocol: Int
        val off: Int
        val src: ByteArray
        val dst: ByteArray
        when (version) {
            4 -> {
                if (size < 20) return null
                val h = (u8(b,0) and 15) * 4
                if (h < 20 || size < h+4) return null
                val len = u16(b,2)
                if (len < h+4 || len > size) return null
                if ((u16(b,6) and 0x3fff) != 0) return null
                protocol = u8(b,9)
                if ((protocol == 17 && len < h+8) ||
                    (protocol == 6 && len < h+20)) return null
                off = h
                src = b.copyOfRange(12,16)
                dst = b.copyOfRange(16,20)
            }
            6 -> {
                if (size < 44) return null
                val length = u16(b,4)
                if (length < 4 || 40 + length > size) return null
                protocol = u8(b,6)
                if ((protocol == 17 && length < 8) ||
                    (protocol == 6 && length < 20)) return null
                // No fragment/extension-header parsing without reassembly.
                off = 40
                src = b.copyOfRange(8,24)
                dst = b.copyOfRange(24,40)
            }
            else -> return null
        }
        if (protocol != 6 && protocol != 17) return null
        val sourcePort = u16(b,off)
        val destPort = u16(b,off+2)
        if (sourcePort == 0 || destPort == 0) return null
        return PacketFlow(version,protocol,
            InetSocketAddress(InetAddress.getByAddress(src),sourcePort),
            InetSocketAddress(InetAddress.getByAddress(dst),destPort))
    }
}

/** Pure decision only. FORWARD does not mean a working forwarding engine exists. */
internal enum class PacketVerdict { DROP, FORWARD }
internal object PacketRoutePolicy {
    fun decide(uid:Int?, full:Set<Int>, background:Set<Int>, foregroundUid:Int?):PacketVerdict {
        if (uid == null || uid < 0) return PacketVerdict.DROP
        if (uid in full) return PacketVerdict.DROP
        if (uid in background && uid != foregroundUid) return PacketVerdict.DROP
        return PacketVerdict.FORWARD
    }
}
