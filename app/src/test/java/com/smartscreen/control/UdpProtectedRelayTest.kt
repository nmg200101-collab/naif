package com.smartscreen.control

import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import org.junit.Assert.*
import org.junit.Test

/**
 * Local-loopback UDP relay tests. No real Android VPN / third party
 * network access. These prove only this bridge's isolated behavior.
 */
class UdpProtectedRelayTest {
    private val loopback = InetAddress.getByName("127.0.0.1")
    private fun flow(port: Int) = PacketFlow(
        4, 17,
        InetSocketAddress(InetAddress.getByName("10.254.77.2"), 40999),
        InetSocketAddress(loopback, port)
    )

    @Test fun foregroundUdpRoundTripUsesProtectedSocket() {
        val server = DatagramSocket(0, loopback)
        val protected = AtomicInteger(0)
        val serverThread = thread(name="udp-test-server", isDaemon=true) {
            try {
                val packet = DatagramPacket(ByteArray(512),512)
                server.receive(packet)
                val output = "reply".toByteArray()
                server.send(DatagramPacket(output, output.size, packet.address, packet.port))
            } catch (_: Exception) { }
        }
        try {
            val bridge = UdpProtectedRelay(
                protect = { protected.incrementAndGet(); true },
                allowedNow = { true },
                readTimeoutMillis = 2000
            )
            val incoming = bridge.roundTrip(UdpTunFrame(flow(server.localPort), "ping".toByteArray()))
            assertNotNull(incoming)
            val parsed = UdpTunPacketCodec.parseOutgoing(incoming!!)!!
            assertEquals(server.localPort,parsed.flow.local.port)
            assertEquals(40999,parsed.flow.remote.port)
            assertArrayEquals("reply".toByteArray(), parsed.payload)
            assertEquals(1,protected.get())
        } finally {
            server.close()
            serverThread.join(1000)
        }
    }

    @Test fun backgroundTrafficNeverCreatesSocket() {
        val protected = AtomicInteger()
        val bridge = UdpProtectedRelay(
            protect = { protected.incrementAndGet(); true },
            allowedNow = { false })
        assertNull(bridge.roundTrip(UdpTunFrame(flow(443), "block".toByteArray())))
        assertEquals(0, protected.get())
    }

    @Test fun failedProtectDoesNotSend() {
        val bridge = UdpProtectedRelay(protect = { false }, allowedNow = { true })
        assertNull(bridge.roundTrip(UdpTunFrame(flow(443), "blocked".toByteArray())))
    }

    @Test fun backgroundChangeBeforeResponseDiscardsReply() {
        val server = DatagramSocket(0,loopback)
        val allowed=AtomicBoolean(true)
        val worker = thread(name="udp-change-test",isDaemon=true) {
            try {
                val request=DatagramPacket(ByteArray(128),128)
                server.receive(request)
                allowed.set(false)
                val response = "should-drop".toByteArray()
                server.send(DatagramPacket(response,response.size,request.address,request.port))
            } catch (_: Exception) { }
        }
        try {
            val bridge=UdpProtectedRelay(protect = { true },
                allowedNow = { allowed.get() },readTimeoutMillis=2000)
            assertNull(bridge.roundTrip(UdpTunFrame(flow(server.localPort),byteArrayOf(1))))
        } finally {
            server.close()
            worker.join(1000)
        }
    }

    @Test fun invalidPacketFailsClosedWithoutNetwork() {
        val protectCalls=AtomicInteger(0)
        val bridge=UdpProtectedRelay(protect = { protectCalls.incrementAndGet(); true },
            allowedNow = { true })
        val frame=UdpTunFrame(flow(443),ByteArray(1490))
        assertNull(bridge.roundTrip(frame))
        assertEquals(0,protectCalls.get())
    }
}
