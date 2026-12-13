package com.smartscreen.control

import android.content.Context
import android.net.ConnectivityManager
import android.os.Build
import android.os.Process

/**
 * Resolves the owning UID of a TCP/UDP flow routed through THIS VPN.
 *
 * Requires Android 10+ (API 29) and a flow whose socket is known to Android.
 * On unsupported/unresolved flows, return null so the future packet
 * classifier can fail closed rather than silently allow traffic.
 *
 * This adapter is not attached to the current discard-only VPN.
 */
internal object PacketOwnerResolver {
    fun resolve(context: Context, flow: PacketFlow): Int? {
        if (Build.VERSION.SDK_INT < 29) return null
        return try {
            val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE)
                as ConnectivityManager
            val uid = cm.getConnectionOwnerUid(flow.protocol, flow.local, flow.remote)
            if (uid == Process.INVALID_UID) null else uid
        } catch (_: Exception) {
            null
        }
    }
}
