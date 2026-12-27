package com.istaryo.satellite

import android.content.Context
import android.util.Log
import androidx.activity.ComponentActivity
import com.google.home.DeviceType
import com.google.home.DeviceTypeFactory
import com.google.home.FactoryRegistry
import com.google.home.ForcePermissionFlow
import com.google.home.Home
import com.google.home.HomeConfig
import com.google.home.HomeDevice
import com.google.home.PermissionsResultStatus
import com.google.home.matter.standard.ColorDimmerSwitchDevice
import com.google.home.matter.standard.ColorTemperatureLightDevice
import com.google.home.matter.standard.DimmableLightDevice
import com.google.home.matter.standard.DimmerSwitchDevice
import com.google.home.matter.standard.ExtendedColorLightDevice
import com.google.home.matter.standard.LevelControl
import com.google.home.matter.standard.LevelControlTrait
import com.google.home.matter.standard.OnOff
import com.google.home.matter.standard.OnOffLightDevice
import com.google.home.matter.standard.OnOffLightSwitchDevice
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeout

internal fun homeLights(context: Context): HomeLights? = GoogleLights(context)

/** Google's Home APIs, for lights and light switches alone: what is not registered here, such as a lock, a door
 * or a camera, the library never shows Ranyar (ADR 0633). */
private class GoogleLights(private val context: Context) : HomeLights {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val types: List<DeviceTypeFactory<out DeviceType>> = listOf(OnOffLightDevice, DimmableLightDevice,
        ColorTemperatureLightDevice, ExtendedColorLightDevice, OnOffLightSwitchDevice, DimmerSwitchDevice, ColorDimmerSwitchDevice)
    // Made when the person first asks for it: nothing of Google's runs before.
    private val client by lazy {
        Home.getClient(context, HomeConfig(coroutineContext = Dispatchers.IO,
            factoryRegistry = FactoryRegistry(traits = listOf(OnOff, LevelControl), types = types)))
    }

    override fun ask(activity: ComponentActivity, then: (Result<Boolean>) -> Unit) {
        val home = try {
            client.also { it.registerActivityResultCallerForPermissions(activity) }
        } catch (error: Exception) {
            return then(Result.failure(error))
        }
        // The person takes as long as they need here.
        answer(null, then) {
            val result = home.requestPermissions(ForcePermissionFlow.FORCE_LAUNCH, null)
            check(result.status != PermissionsResultStatus.ERROR) { "Google Home refused" }
            result.status == PermissionsResultStatus.SUCCESS
        }
    }

    override fun list(then: (Result<List<Light>>) -> Unit) = answer(LIST_MS, then) {
        val rooms = client.rooms().list().associate { it.id to it.name }
        client.devices().list().mapNotNull { device ->
            val type = device.light() ?: return@mapNotNull null
            if (type.trait(OnOff) == null) null
            else Light(device.id.id, device.name, device.roomId?.let(rooms::get)?.takeIf(String::isNotBlank), type.trait(LevelControl) != null)
        }
    }

    override fun set(lights: List<Light>, percent: Int?, then: (List<Light>) -> Unit) {
        scope.launch {
            val devices = runCatching { withTimeout(LIST_MS) { client.devices().list().associateBy { it.id.id } } }.getOrDefault(emptyMap())
            then(lights.map { light ->
                async { light.takeUnless { runCatching { withTimeout(SET_MS) { devices.getValue(light.id).turn(percent) } }.isSuccess } }
            }.awaitAll().filterNotNull())
        }
    }

    private suspend fun HomeDevice.light(): DeviceType? = types.firstOrNull { has(it) }?.let { type(it).first() }

    private suspend fun HomeDevice.turn(percent: Int?) {
        val type = checkNotNull(light())
        val power = checkNotNull(type.trait(OnOff))
        when (percent) {
            null -> power.on()
            0 -> power.off()
            else -> checkNotNull(type.trait(LevelControl)).moveToLevelWithOnOff((percent * BRIGHTEST / 100.0).roundToInt().coerceAtLeast(1).toUByte(),
                null, LevelControlTrait.OptionsBitmap(), LevelControlTrait.OptionsBitmap())
        }
    }

    private fun <T> answer(within: Long?, then: (Result<T>) -> Unit, ask: suspend () -> T) {
        scope.launch {
            then(runCatching { if (within == null) ask() else withTimeout(within) { ask() } }.onFailure {
                Log.w("Istaryo", "Google Home did not answer (${it.javaClass.simpleName})")
            })
        }
    }

    private companion object {
        const val LIST_MS = 10_000L
        const val SET_MS = 8_000L
        const val BRIGHTEST = 254
    }
}
