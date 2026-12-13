package com.smartscreen.control

import org.junit.Assert.*
import org.junit.Test

class PacketFlowInspectorTest {
    private fun ipv4(proto:Int=17):ByteArray {
        val len = if (proto==6) 40 else 28
        val b = ByteArray(len)
        b[0]=0x45
        b[2]=(len ushr 8).toByte(); b[3]=len.toByte()
        b[9]=proto.toByte()
        b[12]=10; b[15]=2; b[16]=1; b[17]=1; b[18]=1; b[19]=1
        b[20]=0x30; b[21]=0x39; b[22]=1; b[23]=(-69).toByte()
        return b
    }
    private fun ipv6():ByteArray {
        val b=ByteArray(48)
        b[0]=0x60; b[5]=8; b[6]=17; b[7]=64
        b[8]=0x20; b[9]=1; b[23]=2
        b[24]=0x20; b[25]=1; b[39]=3
        b[40]=0x30; b[41]=0x39; b[43]=0x35
        return b
    }
    @Test fun parseIpv4UdpForOwnerUidLookup() {
        val f=PacketFlowInspector.outgoing(ipv4())!!
        assertEquals(4,f.ipVersion)
        assertEquals(17,f.protocol)
        assertEquals(12345,f.local.port)
        assertEquals(443,f.remote.port)
        assertEquals("10.0.0.2",f.local.address.hostAddress)
    }
    @Test fun parseIpv4Tcp() {
        assertEquals(6,PacketFlowInspector.outgoing(ipv4(6))!!.protocol)
    }
    @Test fun parseIpv6Udp() {
        val f=PacketFlowInspector.outgoing(ipv6())!!
        assertEquals(6,f.ipVersion)
        assertEquals(53,f.remote.port)
    }
    @Test fun refuseIpv4Fragments() {
        val p=ipv4();p[6]=0x20
        assertNull(PacketFlowInspector.outgoing(p))
    }
    @Test fun refuseIpv6ExtensionWithoutReassembly() {
        val p=ipv6();p[6]=44
        assertNull(PacketFlowInspector.outgoing(p))
    }
    @Test fun refuseTruncationAndLyingLengths() {
        assertNull(PacketFlowInspector.outgoing(ipv4().copyOfRange(0,21)))
        val p=ipv4();p[3]=60
        assertNull(PacketFlowInspector.outgoing(p))
    }
    @Test fun backgroundUidDropsWhileConfirmedForegroundMayForward() {
        assertEquals(PacketVerdict.DROP,
            PacketRoutePolicy.decide(17,emptySet(),setOf(17,18),22))
        assertEquals(PacketVerdict.FORWARD,
            PacketRoutePolicy.decide(17,emptySet(),setOf(17,18),17))
    }
    @Test fun permanentBanCannotBeExempted() {
        assertEquals(PacketVerdict.DROP,
            PacketRoutePolicy.decide(17,setOf(17),setOf(17),17))
    }
    @Test fun unidentifiedTrafficDrops() {
        assertEquals(PacketVerdict.DROP,
            PacketRoutePolicy.decide(null,emptySet(),emptySet(),null))
        assertEquals(PacketVerdict.DROP,
            PacketRoutePolicy.decide(-1,emptySet(),emptySet(),null))
    }
}
