package com.smartscreen.control

import java.net.InetSocketAddress

/**
 * UDP packet codec for the EXPERIMENTAL fixed-TUN pipeline.
 * Pure Kotlin/JVM: no networking is performed here.
 *
 * Only IPv4 packets without options/fragments and IPv6 packets without
 * extension headers are supported. Unsupported frames return null so the
 * future forwarding engine can DROP them. An emitted response is a complete
 * IP packet that can be written to an Android TUN descriptor.
 *
 * Never treat codec success as proof that an application's network was
 * blocked: connection ownership, state, forwarding and device tests remain
 * independent gates.
 */
internal data class UdpTunFrame(
    val flow: PacketFlow,
    val payload: ByteArray
)

internal object UdpTunPacketCodec {
    const val MAX_MTU = 1500

    private fun u8(b: ByteArray, i: Int): Int = b[i].toInt() and 0xff
    private fun u16(b: ByteArray, i: Int): Int = (u8(b, i) shl 8) or u8(b, i + 1)
    private fun put16(b: ByteArray, i: Int, value: Int) {
        b[i] = (value ushr 8).toByte()
        b[i + 1] = value.toByte()
    }
    private fun addWords(bytes: ByteArray, start: Int = 0, size: Int = bytes.size): Long {
        var sum = 0L
        var index = start
        val end = start + size
        while (index + 1 < end) {
            sum += ((bytes[index].toInt() and 255) shl 8) or
                (bytes[index + 1].toInt() and 255)
            index += 2
        }
        if (index < end) sum += (bytes[index].toInt() and 255) shl 8
        return sum
    }
    private fun finishChecksum(input: Long): Int {
        var sum = input
        while (sum > 65535L) sum = (sum and 0xffffL) + (sum ushr 16)
        return sum.toInt().inv() and 0xffff
    }
    private fun transportChecksum(version: Int, source: ByteArray, target: ByteArray, udp: ByteArray): Int {
        val pseudo = if (version == 4) ByteArray(12) else ByteArray(40)
        if (version == 4) {
            source.copyInto(pseudo, 0)
            target.copyInto(pseudo, 4)
            pseudo[9] = 17
            put16(pseudo, 10, udp.size)
        } else {
            source.copyInto(pseudo, 0)
            target.copyInto(pseudo, 16)
            pseudo[34] = (udp.size ushr 8).toByte()
            pseudo[35] = udp.size.toByte()
            pseudo[39] = 17
        }
        return finishChecksum(addWords(pseudo) + addWords(udp))
    }

    /**
     * Validated UDP extraction. Ignore bytes trailing the declared IP packet
     * length. Reject fragmentation, IPv6 extension headers and invalid UDP
     * length; never parse packets with a truncated UDP payload.
     */
    fun parseOutgoing(bytes: ByteArray, count: Int = bytes.size): UdpTunFrame? {
        val flow = PacketFlowInspector.outgoing(bytes, count) ?: return null
        if (flow.protocol != 17) return null
        val offset: Int
        val available: Int
        if (flow.ipVersion == 4) {
            val ihl = (u8(bytes, 0) and 0x0f) * 4
            // IPv4 header options are deliberately unsupported for now.
            if (ihl != 20 || count < 28) return null
            val declared = u16(bytes, 2)
            if (declared < 28 || declared > count) return null
            offset = 20
            available = declared - offset
        } else {
            if (count < 48 || u8(bytes, 6) != 17) return null
            offset = 40
            available = u16(bytes, 4)
            if (available < 8 || available + 40 > count) return null
        }
        val udpLength = u16(bytes, offset + 4)
        if (udpLength < 8 || udpLength > available) return null
        // IPv6 cannot carry UDP checksum zero. IPv4 can.
        if (flow.ipVersion == 6 && u16(bytes, offset + 6) == 0) return null
        return UdpTunFrame(flow, bytes.copyOfRange(offset + 8, offset + udpLength))
    }

    /**
     * Build an inbound UDP response to a previously parsed outgoing flow.
     * The source/destination addresses and ports are reversed. The packet
     * is dropped rather than fragmented if it exceeds the configured TUN MTU.
     */
    fun response(flow: PacketFlow, payload: ByteArray, mtu: Int = MAX_MTU): ByteArray? {
        if (flow.protocol != 17 || flow.ipVersion !in setOf(4, 6)) return null
        val headerSize = if (flow.ipVersion == 4) 20 else 40
        val udpSize = 8L + payload.size
        val total = headerSize.toLong() + udpSize
        if (mtu !in 68..65535 || total > mtu || udpSize > 65535 || total > 65535) return null
        val source = flow.remote.address.address
        val destination = flow.local.address.address
        val addressSize = if (flow.ipVersion == 4) 4 else 16
        if (source.size != addressSize || destination.size != addressSize) return null
        if (flow.remote.port !in 1..65535 || flow.local.port !in 1..65535) return null
        val udp = ByteArray(udpSize.toInt())
        put16(udp, 0, flow.remote.port)
        put16(udp, 2, flow.local.port)
        put16(udp, 4, udp.size)
        payload.copyInto(udp, 8)
        val udpChecksum = transportChecksum(flow.ipVersion, source, destination, udp)
        put16(udp, 6, if (udpChecksum == 0) 0xffff else udpChecksum)

        val packet = ByteArray(total.toInt())
        if (flow.ipVersion == 4) {
            packet[0] = 0x45
            put16(packet, 2, packet.size)
            packet[8] = 64
            packet[9] = 17
            source.copyInto(packet, 12)
            destination.copyInto(packet, 16)
            put16(packet, 10, finishChecksum(addWords(packet, 0, 20)))
        } else {
            packet[0] = 0x60
            put16(packet, 4, udp.size)
            packet[6] = 17
            packet[7] = 64
            source.copyInto(packet, 8)
            destination.copyInto(packet, 24)
        }
        udp.copyInto(packet, headerSize)
        return packet
    }
}
