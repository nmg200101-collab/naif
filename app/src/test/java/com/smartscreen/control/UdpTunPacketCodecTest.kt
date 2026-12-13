package com.smartscreen.control

import java.net.InetAddress
import java.net.InetSocketAddress
import org.junit.Assert.*
import org.junit.Test

/** Deterministic codec tests, not proof of working VPN forwarding. */
class UdpTunPacketCodecTest {
    private fun flow(v6: Boolean = false) = PacketFlow(
        if(v6) 6 else 4,
        17,
        InetSocketAddress(InetAddress.getByName(if(v6) "2001:db8::2" else "10.0.0.2"), 12345),
        InetSocketAddress(InetAddress.getByName(if(v6) "2001:4860::8888" else "8.8.8.8"), 53)
    )
    private fun words(b:ByteArray,start:Int=0, n:Int=b.size): Long {
        var sum=0L
        var i=start
        while(i+1<start+n) {
            sum += ((b[i].toInt() and 255) shl 8) or (b[i+1].toInt() and 255)
            i+=2
        }
        if(i<start+n) sum+=(b[i].toInt() and 255) shl 8
        while(sum>65535L) sum=(sum and 0xffffL)+(sum ushr 16)
        return sum
    }

    @Test fun ipv4ReplyHasReverseTupleAndPayload() {
        val sent = byteArrayOf(4,5,6,7,8)
        val raw = UdpTunPacketCodec.response(flow(),sent)!!
        assertEquals(33,raw.size)
        val result=UdpTunPacketCodec.parseOutgoing(raw)!!
        assertEquals(53,result.flow.local.port)
        assertEquals(12345,result.flow.remote.port)
        assertEquals("8.8.8.8",result.flow.local.address.hostAddress)
        assertArrayEquals(sent,result.payload)
        assertEquals(65535L,words(raw,0,20))
    }
    @Test fun ipv6UdpReplyMustHaveValidNonZeroChecksum() {
        val raw = UdpTunPacketCodec.response(flow(true),byteArrayOf(1,2,3,4,5))!!
        assertEquals(53,raw.size)
        val result=UdpTunPacketCodec.parseOutgoing(raw)!!
        assertEquals(53,result.flow.local.port)
        assertEquals(12345,result.flow.remote.port)
        assertArrayEquals(byteArrayOf(1,2,3,4,5),result.payload)
        val offset=40
        val c = (raw[offset+6].toInt() and 255) shl 8 or (raw[offset+7].toInt() and 255)
        assertTrue(c != 0)
    }
    @Test fun rejectIpv6ZeroChecksum() {
        val raw=UdpTunPacketCodec.response(flow(true),byteArrayOf(1))!!
        raw[46]=0;raw[47]=0
        assertNull(UdpTunPacketCodec.parseOutgoing(raw))
    }
    @Test fun rejectMalformedUdpLength() {
        val raw=UdpTunPacketCodec.response(flow(),byteArrayOf(1,2,3))!!
        raw[24]=0;raw[25]=7
        assertNull(UdpTunPacketCodec.parseOutgoing(raw))
        val tooLong=UdpTunPacketCodec.response(flow(),byteArrayOf(1,2,3))!!
        tooLong[24]=0;tooLong[25]=100
        assertNull(UdpTunPacketCodec.parseOutgoing(tooLong))
    }
    @Test fun rejectFragmentsAndUnsupportedIP() {
        val raw=UdpTunPacketCodec.response(flow(),byteArrayOf(1))!!
        raw[6]=0x20
        assertNull(UdpTunPacketCodec.parseOutgoing(raw))
        raw[0]=0x65
        assertNull(UdpTunPacketCodec.parseOutgoing(raw))
    }
    @Test fun dropInsteadOfFragmentingOversizedResponses() {
        assertNull(UdpTunPacketCodec.response(flow(true),ByteArray(1453)))
        assertNotNull(UdpTunPacketCodec.response(flow(true),ByteArray(1452)))
        assertNull(UdpTunPacketCodec.response(flow(),ByteArray(1473)))
        assertNotNull(UdpTunPacketCodec.response(flow(),ByteArray(1472)))
    }
    @Test fun emptyUdpPayloadMayBeEncoded() {
        val raw=UdpTunPacketCodec.response(flow(),byteArrayOf())!!
        assertEquals(28,raw.size)
        assertTrue(UdpTunPacketCodec.parseOutgoing(raw)!!.payload.isEmpty())
    }
    @Test fun unsupportedTcpCannotBeEncodedAsUdp() {
        val f=flow().copy(protocol=6)
        assertNull(UdpTunPacketCodec.response(f,byteArrayOf(1)))
    }
}
