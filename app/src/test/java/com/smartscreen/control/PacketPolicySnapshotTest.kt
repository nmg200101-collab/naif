package com.smartscreen.control

import org.junit.Assert.assertEquals
import org.junit.Test

class PacketPolicySnapshotTest {
    @Test fun allSelectedBackgroundUidsAreDeniedWhenAnotherAppIsOpen() {
        val policy = PacketPolicySnapshot(
            emptySet(), setOf(12001,12002,12003), 13000)
        for (uid in 12001..12003)
            assertEquals(PacketVerdict.DROP,policy.decision(uid))
    }

    @Test fun openingOnlyOneSelectedAppDoesNotUnblockOthers() {
        val policy = PacketPolicySnapshot(
            emptySet(), setOf(12001,12002,12003),12002)
        assertEquals(PacketVerdict.DROP,policy.decision(12001))
        assertEquals(PacketVerdict.FORWARD,policy.decision(12002))
        assertEquals(PacketVerdict.DROP,policy.decision(12003))
    }

    @Test fun fullBlockOverridesEvenCurrentlyOpenedApp() {
        val policy=PacketPolicySnapshot(setOf(12002),setOf(12002),12002)
        assertEquals(PacketVerdict.DROP,policy.decision(12002))
    }

    @Test fun lossOfForegroundKnowledgeNeverUnblocksBackgroundApps() {
        val policy=PacketPolicySnapshot(emptySet(),setOf(12001,12002),null)
        assertEquals(PacketVerdict.DROP,policy.decision(12001))
        assertEquals(PacketVerdict.DROP,policy.decision(12002))
    }

    @Test fun absentUidMustNotBeForwarded() {
        val policy=PacketPolicySnapshot(emptySet(),setOf(12001),12001)
        assertEquals(PacketVerdict.DROP,policy.decision(null))
        assertEquals(PacketVerdict.DROP,policy.decision(-1))
    }

    @Test fun unrelatedAppShouldRemainAllowed() {
        val policy=PacketPolicySnapshot(setOf(12001),setOf(12002),12003)
        assertEquals(PacketVerdict.FORWARD,policy.decision(13000))
    }
}
