package com.smartscreen.control

import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.SocketTimeoutException

/**
 * Experimental protected UDP bridge for a future fixed-TUN VPN.
 *
 * Every outgoing packet and its response must be authorized against CURRENT
 * foreground state, never merely the decision made when the flow began.
 * The caller MUST run this on an IO worker, not the main/UI thread.
 *
 * The current VPN does not invoke this class. TCP forwarding, multi-packet
 * UDP sessions, proper retransmission and Android device-level proof are
 * still outstanding; this is NOT a complete firewall or a release feature.
 */
internal class UdpProtectedRelay(
    private val protect: (DatagramSocket) -> Boolean,
    private val allowedNow: () -> Boolean,
    private val mtu: Int = UdpTunPacketCodec.MAX_MTU,
    private val readTimeoutMillis: Int = 1000
) {
    init {
        require(mtu in 68..1500)
        require(readTimeoutMillis in 1..5000)
    }

    /**
     * This synchronous, one-datagram primitive deliberately opens a fresh
     * protected socket. A later bounded session manager can reuse sockets
     * with a strict UID+5-tuple key and timeouts.
     */
    fun roundTrip(frame: UdpTunFrame): ByteArray? {
        if (frame.flow.protocol != 17 || !allowedNow()) return null
        val overhead = if (frame.flow.ipVersion == 4) 28 else 48
        if (frame.payload.size > mtu - overhead) return null
        return try {
            DatagramSocket().use { socket ->
                if (!protect(socket) || !allowedNow()) return null
                socket.soTimeout = readTimeoutMillis
                socket.connect(frame.flow.remote)
                if (!allowedNow()) return null
                val sent = DatagramPacket(frame.payload, frame.payload.size)
                socket.send(sent)
                val incoming = DatagramPacket(ByteArray(mtu), mtu)
                socket.receive(incoming)
                // A packet received after the app entered background must
                // never be injected into the app's TUN interface.
                if (!allowedNow()) return null
                val reply = incoming.data.copyOfRange(
                    incoming.offset, incoming.offset + incoming.length)
                UdpTunPacketCodec.response(frame.flow, reply, mtu)
            }
        } catch (_: SocketTimeoutException) {
            null
        } catch (_: Exception) {
            // Fail closed; never bypass VPN on a transport error.
            null
        }
    }
}
