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
import com.google.home.HomeException
import com.google.home.Id
import com.google.home.PermissionsResultStatus
import com.google.home.Structure
import com.google.home.automation.Automation
import com.google.home.automation.automation
import com.google.home.google.AssistantFulfillment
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
import com.google.home.matter.standard.SpeakerDevice
import com.google.home.matter.standard.TemperatureMeasurement
import com.google.home.matter.standard.TemperatureSensorDevice
import com.google.home.matter.standard.Thermostat
import com.google.home.matter.standard.ThermostatDevice
import com.google.home.matter.standard.ThermostatTrait.SystemModeEnum
import com.google.home.matter.standard.ThermostatUserInterfaceConfiguration
import com.google.home.matter.standard.ThermostatUserInterfaceConfigurationTrait.TemperatureDisplayModeEnum
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeout

internal fun homeLights(context: Context): HomeLights? = GoogleLights(context)

/** Google's Home APIs, for lights, light switches, thermostats and speakers alone: what is not registered here, such as a
 * lock, a door or a camera, the library never shows Ranyar (ADR 0645, ADR 0654, ADR 0655). */
private class GoogleLights(private val context: Context) : HomeLights {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val types: List<DeviceTypeFactory<out DeviceType>> = listOf(OnOffLightDevice, DimmableLightDevice,
        ColorTemperatureLightDevice, ExtendedColorLightDevice, OnOffLightSwitchDevice, DimmerSwitchDevice, ColorDimmerSwitchDevice)
    // Made when the person first asks for it: nothing of Google's runs before.
    private val client by lazy {
        Home.getClient(context, HomeConfig(coroutineContext = Dispatchers.IO,
            factoryRegistry = FactoryRegistry(traits = listOf(OnOff, LevelControl, Thermostat, ThermostatUserInterfaceConfiguration, TemperatureMeasurement, AssistantFulfillment),
                types = types + ThermostatDevice + TemperatureSensorDevice + SpeakerDevice)))
    }
    // The automations of this run of the app, each of which it deletes itself.
    private val made = mutableSetOf<Id>()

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
        inRooms { room ->
            val type = light() ?: return@inRooms null
            if (type.trait(OnOff) == null) null else Light(id.id, name, room, type.trait(LevelControl) != null)
        }
    }

    override fun set(lights: List<Light>, percent: Int?, then: (List<Light>) -> Unit) = tell(lights, Light::id, then) { turn(percent) }

    override fun rooms(then: (Result<List<String>>) -> Unit) = answer(LIST_MS, then) { client.rooms().list().map { it.name } }

    override fun heaters(then: (Result<List<Heater>>) -> Unit) = answer(LIST_MS, then) {
        inRooms { room ->
            if (!has(ThermostatDevice)) return@inRooms if (!has(TemperatureSensorDevice)) null
                else Heater(id.id, name, room, Heater.Mode.MEASURES, target = null, now = type(TemperatureSensorDevice).first().trait(TemperatureMeasurement)?.measuredValue?.toInt())
            val type = type(ThermostatDevice).first()
            val thermostat = type.trait(Thermostat) ?: return@inRooms null
            val mode = when (thermostat.systemMode) {
                SystemModeEnum.Heat, SystemModeEnum.EmergencyHeat, SystemModeEnum.Auto -> Heater.Mode.HEATS
                SystemModeEnum.Cool, SystemModeEnum.Precooling -> Heater.Mode.COOLS
                SystemModeEnum.Off -> Heater.Mode.OFF
                // One that only heats may name no mode.
                null -> if (thermostat.occupiedHeatingSetpoint != null) Heater.Mode.HEATS else Heater.Mode.OTHER
                else -> Heater.Mode.OTHER
            }
            val least = (thermostat.minHeatSetpointLimit ?: thermostat.absMinHeatSetpointLimit)?.toInt() ?: HeatOrder.LEAST
            val most = (thermostat.maxHeatSetpointLimit ?: thermostat.absMaxHeatSetpointLimit)?.toInt() ?: HeatOrder.MOST
            val limited = least < most
            Heater(id.id, name, room, mode,
                target = (if (mode == Heater.Mode.COOLS) thermostat.occupiedCoolingSetpoint else thermostat.occupiedHeatingSetpoint)?.toInt(),
                now = thermostat.localTemperature?.toInt(),
                least = if (limited) least else HeatOrder.LEAST, most = if (limited) most else HeatOrder.MOST,
                switches = thermostat.supports(Thermostat.Attribute.systemMode),
                fahrenheit = type.trait(ThermostatUserInterfaceConfiguration)?.temperatureDisplayMode == TemperatureDisplayModeEnum.Fahrenheit)
        }.also { found -> Log.i("Istaryo", "Google Home shares ${found.size} thermostats and sensors: ${found.groupingBy { it.mode }.eachCount()}") }
    }

    override fun heat(changes: List<Warmth>, then: (List<Heater>) -> Unit) =
        tell(changes, { it.heater.id }, { left -> then(left.map(Warmth::heater)) }) { change ->
            var thermostat = checkNotNull(type(ThermostatDevice).first().trait(Thermostat))
            change.on?.let { on -> thermostat = thermostat.update { setSystemMode(if (on) SystemModeEnum.Heat else SystemModeEnum.Off) } }
            change.to?.let { to -> thermostat.update { setOccupiedHeatingSetpoint(to.toShort()) } }
        }

    override fun speakers(then: (Result<List<Speaker>>) -> Unit) = answer(LIST_MS, then) {
        inRooms { room ->
            if (!has(SpeakerDevice)) return@inRooms null
            val level = type(SpeakerDevice).first().trait(LevelControl)
            Speaker(id.id, name, room, level?.currentLevel?.let { (it.toInt() * 100.0 / BRIGHTEST).roundToInt().coerceAtMost(100) })
        }.also { found -> Log.i("Istaryo", "Google Home shares ${found.size} speakers") }
    }

    /** Google lets no app speak to a speaker's assistant, but an automation may. So one is made, run once by hand and
     * deleted again. It has no other starter, so one that is left behind does nothing. */
    override fun ask(speakers: List<Speaker>, request: SpeakerRequest, then: (Boolean) -> Unit) {
        scope.launch {
            var home: Structure? = null
            var automation: Automation? = null
            val taken = runCatching {
                withTimeout(ASK_MS) {
                    val devices = client.devices().list().filter { device -> speakers.any { it.id == device.id.id } }
                    check(devices.size == speakers.size) { "A speaker is gone" }
                    home = checkNotNull(devices.first().structure())
                    // Ranyar ended before it could delete these. Failing to costs nothing: they never run by themselves.
                    runCatching { home.automations().list().filter { it.name == ASKS && it.description == ONCE && it.id !in made }.forEach { home.deleteAutomation(it.id) } }
                    automation = home.createAutomation(automation {
                        name = ASKS
                        description = ONCE
                        sequential {
                            manualStarter()
                            for (device in devices) action(device, SpeakerDevice) { command(AssistantFulfillment.okGoogle(request.sentence)) }
                        }
                    }).also { made += it.id }
                    if (!automation.isValid) Log.w("Istaryo", "Google Home took no request for a speaker: ${automation.validationIssues.map { it.issueType }}")
                    check(automation.isValid && automation.manuallyExecutable)
                    automation.execute()
                }
            }.onSuccess { Log.i("Istaryo", "Google Home took a request for a speaker") }
                .onFailure { Log.w("Istaryo", "Google Home passed nothing on to a speaker (${why(it)})") }.isSuccess
            then(taken)
            val left = automation ?: return@launch
            // Deleted while it runs, it might not reach the speaker.
            if (taken) delay(RUN_MS)
            runCatching { home?.deleteAutomation(left.id) }.onSuccess { Log.i("Istaryo", "The request for a speaker is deleted") }
                .onFailure { Log.w("Istaryo", "A request for a speaker stays until the next one (${why(it)})") }
            made -= left.id
        }
    }

    override fun volume(levels: List<Pair<Speaker, Int>>, then: (List<Speaker>) -> Unit) =
        tell(levels, { it.first.id }, { left -> then(left.map { it.first }) }) { (_, percent) ->
            checkNotNull(type(SpeakerDevice).first().trait(LevelControl)).moveToLevel((percent * BRIGHTEST / 100.0).roundToInt().toUByte(),
                null, LevelControlTrait.OptionsBitmap(), LevelControlTrait.OptionsBitmap())
        }

    /** What [make] makes of each device, given its room. */
    private suspend fun <T : Any> inRooms(make: suspend HomeDevice.(String?) -> T?): List<T> {
        val rooms = client.rooms().list().associate { it.id to it.name }
        return client.devices().list().mapNotNull { it.make(it.roomId?.let(rooms::get)?.takeIf(String::isNotBlank)) }
    }

    /** Has the device of each order do it, all at once. Answers with the orders that were not followed. */
    private fun <T : Any> tell(orders: List<T>, id: (T) -> String, then: (List<T>) -> Unit, act: suspend HomeDevice.(T) -> Unit) {
        scope.launch {
            val devices = runCatching { withTimeout(LIST_MS) { client.devices().list().associateBy { it.id.id } } }.getOrDefault(emptyMap())
            then(orders.map { order ->
                async {
                    order.takeUnless {
                        runCatching { withTimeout(SET_MS) { devices.getValue(id(order)).act(order) } }
                            .onFailure { Log.w("Istaryo", "A device of Google Home did not follow (${why(it)})") }.isSuccess
                    }
                }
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
                Log.w("Istaryo", "Google Home did not answer (${why(it)})")
            })
        }
    }

    /** Google's messages may name a device, so only its number for the error is written down. */
    private fun why(error: Throwable) = if (error is HomeException) "HomeException ${error.error.code}" else error.javaClass.simpleName

    private companion object {
        const val LIST_MS = 10_000L
        const val SET_MS = 12_000L
        const val ASK_MS = 20_000L
        const val RUN_MS = 10_000L
        /** The highest level, of a light and of a speaker. */
        const val BRIGHTEST = 254
        /** By these two an automation is known as Ranyar's own. The home's members may see it for a moment. */
        const val ASKS = "Ranyar: ask a speaker"
        const val ONCE = "Made by Ranyar to pass on what you asked Echo. It runs once and is deleted by itself."
    }
}
