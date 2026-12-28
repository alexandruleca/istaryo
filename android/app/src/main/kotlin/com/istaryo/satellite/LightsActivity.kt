package com.istaryo.satellite

import android.os.Bundle
import androidx.activity.ComponentActivity

/** Holds Google's consent screen, which must be asked for from an activity being created, then returns to Settings.
 * An activity of its own, so that nothing of Google's library runs in Ranyar before the person taps Connect. */
class LightsActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Made anew after Android ended the process: Google's answer has no one left to hear it.
        if (savedInstanceState != null) return done()
        (application as IstaryoApp).lights.ask(this, ::done)
    }

    private fun done() {
        if (isFinishing) return
        startActivity(QuickAction.intent(this, QuickAction.GOOGLE_HOME))
        finish()
    }
}
