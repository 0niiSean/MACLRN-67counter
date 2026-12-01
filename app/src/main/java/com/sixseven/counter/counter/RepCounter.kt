package com.sixseven.counter.counter

import com.sixseven.counter.pose.LandmarkFrame

/**
 * Shared counter seam. Member B records frames and shows [count].
 * Member A feeds frames and treats a `true` return as the moment a rep completes.
 */
interface RepCounter {
    val count: Int

    /** Feed one frame. Returns true when this frame completes a rep. */
    fun onFrame(frame: LandmarkFrame): Boolean

    fun reset()
}
