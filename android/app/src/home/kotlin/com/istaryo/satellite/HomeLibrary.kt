package com.istaryo.satellite

import android.content.Context
import android.util.Log
import androidx.activity.ComponentActivity
import com.google.home.ConnectivityState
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
import com.google.home.Trait
import com.google.home.TraitFactory
import com.google.home.google.ArmDisarm
import com.google.home.google.ArmDisarmTrait
import com.google.home.google.AssistantFulfillment
import com.google.home.google.GoogleAirCoolerDevice
import com.google.home.google.GoogleAirFreshenerDevice
import com.google.home.google.GoogleAudioVideoReceiverDevice
import com.google.home.google.GoogleCoffeeMakerDevice
import com.google.home.google.GoogleDoorDevice
import com.google.home.google.GoogleGameConsoleDevice
import com.google.home.google.GoogleGarageDevice
import com.google.home.google.GoogleGateDevice
import com.google.home.google.GoogleSecuritySystemDevice
import com.google.home.google.GoogleSetTopBoxDevice
import com.google.home.google.GoogleSoundbarDevice
import com.google.home.google.GoogleSpeakerGroupDevice
import com.google.home.google.GoogleSpeakerPairDevice
import com.google.home.google.GoogleStreamingBoxDevice
import com.google.home.google.GoogleStreamingSoundbarDevice
import com.google.home.google.GoogleStreamingStickDevice
import com.google.home.google.GoogleTVDevice
import com.google.home.google.GoogleVentilatorDevice
import com.google.home.google.GoogleWaterLeakSensorDevice
import com.google.home.google.LockUnlock
import com.google.home.google.LockUnlockTrait
import com.google.home.google.OpenClose
import com.google.home.matter.standard.AirPurifierDevice
import com.google.home.matter.standard.AirQuality
import com.google.home.matter.standard.AirQualitySensorDevice
import com.google.home.matter.standard.AirQualityTrait.AirQualityEnum
import com.google.home.matter.standard.BasicVideoPlayerDevice
import com.google.home.matter.standard.BooleanState
import com.google.home.matter.standard.CastingVideoPlayerDevice
import com.google.home.matter.standard.ClosureControl
import com.google.home.matter.standard.ClosureControlTrait
import com.google.home.matter.standard.ClosureDevice
import com.google.home.matter.standard.ColorDimmerSwitchDevice
import com.google.home.matter.standard.ColorTemperatureLightDevice
import com.google.home.matter.standard.ContactSensorDevice
import com.google.home.matter.standard.DimmableLightDevice
import com.google.home.matter.standard.DimmablePlugInUnitDevice
import com.google.home.matter.standard.DimmerSwitchDevice
import com.google.home.matter.standard.DishwasherDevice
import com.google.home.matter.standard.DoorLock
import com.google.home.matter.standard.DoorLockDevice
import com.google.home.matter.standard.DoorLockTrait
import com.google.home.matter.standard.ExtendedColorLightDevice
import com.google.home.matter.standard.ExtractorHoodDevice
import com.google.home.matter.standard.FanControl
import com.google.home.matter.standard.FanControlTrait.FanModeEnum
import com.google.home.matter.standard.FanDevice
import com.google.home.matter.standard.HumiditySensorDevice
import com.google.home.matter.standard.LaundryDryerDevice
import com.google.home.matter.standard.LaundryWasherDevice
import com.google.home.matter.standard.LevelControl
import com.google.home.matter.standard.LevelControlTrait
import com.google.home.matter.standard.MediaPlayback
import com.google.home.matter.standard.MediaPlaybackTrait
import com.google.home.matter.standard.MountedDimmableLoadControlDevice
import com.google.home.matter.standard.MountedOnOffControlDevice
import com.google.home.matter.standard.OccupancySensing
import com.google.home.matter.standard.OccupancySensorDevice
import com.google.home.matter.standard.OnOff
import com.google.home.matter.standard.OnOffLightDevice
import com.google.home.matter.standard.OnOffLightSwitchDevice
import com.google.home.matter.standard.OnOffPluginUnitDevice
import com.google.home.matter.standard.OperationalState
import com.google.home.matter.standard.OperationalStateTrait
import com.google.home.matter.standard.OvenDevice
import com.google.home.matter.standard.RelativeHumidityMeasurement
import com.google.home.matter.standard.RoboticVacuumCleanerDevice
import com.google.home.matter.standard.RoomAirConditionerDevice
import com.google.home.matter.standard.RvcOperationalState
import com.google.home.matter.standard.RvcOperationalStateTrait
import com.google.home.matter.standard.RvcRunMode
import com.google.home.matter.standard.RvcRunModeTrait
import com.google.home.matter.standard.SmokeCOAlarmDevice
import com.google.home.matter.standard.SmokeCoAlarm
import com.google.home.matter.standard.SmokeCoAlarmTrait
import com.google.home.matter.standard.SpeakerDevice
import com.google.home.matter.standard.TemperatureMeasurement
import com.google.home.matter.standard.TemperatureSensorDevice
import com.google.home.matter.standard.Thermostat
import com.google.home.matter.standard.ThermostatDevice
import com.google.home.matter.standard.ThermostatTrait.SystemModeEnum
import com.google.home.matter.standard.ThermostatUserInterfaceConfiguration
import com.google.home.matter.standard.ThermostatUserInterfaceConfigurationTrait.TemperatureDisplayModeEnum
import com.google.home.matter.standard.WaterLeakDetectorDevice
import com.google.home.matter.standard.WindowCovering
import com.google.home.matter.standard.WindowCoveringDevice
import com.istaryo.satellite.Gadget.Act
import com.istaryo.satellite.Gadget.Doing
import com.istaryo.satellite.Gadget.Kind
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.merge
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.withTimeoutOrNull

internal fun homeLights(context: Context): HomeLights? = GoogleLights(context)

/** Google's Home APIs. What is not registered here, such as a camera, a doorbell or a water valve, the library never shows
 * Ranyar (ADR 0645, ADR 0654, ADR 0655, ADR 0671). Of what guards the home it only ever sends the four commands in
 * [send], which lock, close or arm (ADR 0673); GuardsTest reads this file for any other. */
private class GoogleLights(private val context: Context) : HomeLights {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val types: List<DeviceTypeFactory<out DeviceType>> = listOf(OnOffLightDevice, DimmableLightDevice,
        ColorTemperatureLightDevice, ExtendedColorLightDevice, OnOffLightSwitchDevice, DimmerSwitchDevice, ColorDimmerSwitchDevice)
    /** The other devices, by what Ranyar takes them for. */
    private val others: List<Pair<DeviceTypeFactory<out DeviceType>, Kind>> = listOf(
        // A plug that also names itself something better is that.
        FanDevice to Kind.FAN, GoogleVentilatorDevice to Kind.FAN, AirPurifierDevice to Kind.PURIFIER, ExtractorHoodDevice to Kind.HOOD,
        RoomAirConditionerDevice to Kind.CONDITIONER, GoogleAirCoolerDevice to Kind.CONDITIONER,
        GoogleTVDevice to Kind.TV, CastingVideoPlayerDevice to Kind.TV, BasicVideoPlayerDevice to Kind.TV,
        WindowCoveringDevice to Kind.COVER, RoboticVacuumCleanerDevice to Kind.VACUUM,
        LaundryWasherDevice to Kind.WASHER, LaundryDryerDevice to Kind.DRYER, DishwasherDevice to Kind.DISHWASHER, OvenDevice to Kind.OVEN,
        SmokeCOAlarmDevice to Kind.SMOKE, WaterLeakDetectorDevice to Kind.LEAK, GoogleWaterLeakSensorDevice to Kind.LEAK,
        ContactSensorDevice to Kind.CONTACT, OccupancySensorDevice to Kind.MOTION, AirQualitySensorDevice to Kind.AIR, HumiditySensorDevice to Kind.HUMIDITY,
        GoogleCoffeeMakerDevice to Kind.OTHER, GoogleAirFreshenerDevice to Kind.OTHER, GoogleAudioVideoReceiverDevice to Kind.OTHER, GoogleGameConsoleDevice to Kind.OTHER,
        GoogleSetTopBoxDevice to Kind.OTHER, GoogleSoundbarDevice to Kind.OTHER, GoogleStreamingSoundbarDevice to Kind.OTHER, GoogleStreamingBoxDevice to Kind.OTHER, GoogleStreamingStickDevice to Kind.OTHER,
        OnOffPluginUnitDevice to Kind.PLUG, DimmablePlugInUnitDevice to Kind.PLUG, MountedOnOffControlDevice to Kind.PLUG, MountedDimmableLoadControlDevice to Kind.PLUG,
    )
    private val plugs = others.filter { (_, kind) -> kind == Kind.PLUG }.map { it.first }
    /** A speaker, and several that play as one, which Google keeps as a device of its own (ADR 0675). */
    private val sounding: List<DeviceTypeFactory<out DeviceType>> = listOf(GoogleSpeakerGroupDevice, SpeakerDevice, GoogleSpeakerPairDevice)
    /** What guards a way into the home, by what Ranyar takes it for: the first that fits. */
    private val guarding: List<Pair<DeviceTypeFactory<out DeviceType>, Guard.Kind>> = listOf(
        GoogleSecuritySystemDevice to Guard.Kind.ALARM, GoogleGarageDevice to Guard.Kind.GARAGE, GoogleGateDevice to Guard.Kind.GATE,
        DoorLockDevice to Guard.Kind.LOCK, GoogleDoorDevice to Guard.Kind.DOOR, ClosureDevice to Guard.Kind.DOOR)
    private val traits: List<TraitFactory<out Trait>> = listOf(OnOff, LevelControl, Thermostat, ThermostatUserInterfaceConfiguration, TemperatureMeasurement, AssistantFulfillment,
        FanControl, WindowCovering, RvcRunMode, RvcOperationalState, OperationalState, MediaPlayback, BooleanState, OccupancySensing, RelativeHumidityMeasurement, AirQuality, SmokeCoAlarm,
        DoorLock, LockUnlock, OpenClose, ClosureControl, ArmDisarm)
    private val known = types + ThermostatDevice + TemperatureSensorDevice + sounding + others.map { it.first } + guarding.map { it.first }
    // Made when the person first asks for it: nothing of Google's runs before.
    private val client by lazy {
        Home.getClient(context, HomeConfig(coroutineContext = Dispatchers.IO,
            factoryRegistry = FactoryRegistry(traits = traits, types = known)))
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
            // An opener or a lock that calls itself a light as well is none: its switch may open a way in.
            val type = light(room).takeIf { guardTypes().isEmpty() } ?: return@inRooms null
            if (type.trait(OnOff) == null) null else Light(id.id, name, room, type.trait(LevelControl) != null)
        }.also { found ->
            val devices = client.devices().list()
            Log.i("Istaryo", "Google Home shares ${found.size} lights, ${devices.count { device -> plugs.any { device.has(it) } && found.any { it.id == device.id.id } }} of them on a plug; " +
                "${devices.count { device -> known.none { device.has(it) } }} of ${devices.size} devices are of no kind that Ranyar knows")
        }
    }

    override fun set(lights: List<Light>, percent: Int?, then: (List<Light>) -> Unit) = tell(lights, Light::id, then) { turn(it.room, percent) }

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
            val type = sounds() ?: return@inRooms null
            Speaker(id.id, name, room, type.trait(LevelControl)?.currentLevel?.let { (it.toInt() * 100.0 / BRIGHTEST).roundToInt().coerceAtMost(100) },
                group = type !is SpeakerDevice, away = away(listOf(type)))
        }.also { found -> Log.i("Istaryo", "Google Home shares ${found.size} speakers, ${found.count { it.group }} of them groups") }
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
            checkNotNull(sounds()?.trait(LevelControl)).moveToLevel((percent * BRIGHTEST / 100.0).roundToInt().toUByte(),
                null, LevelControlTrait.OptionsBitmap(), LevelControlTrait.OptionsBitmap())
        }

    override fun gadgets(then: (Result<List<Gadget>>) -> Unit) = answer(LIST_MS, then) {
        inRooms { room ->
            // The first kind it has: a purifier that measures the air is no sensor. A lamp or a speaker is no plug, but a television may be a speaker too.
            others.firstOrNull { (type, _) -> has(type) }?.takeUnless { (_, kind) -> kind in setOf(Kind.PLUG, Kind.OTHER) && (light(room) != null || sounding.any { has(it) }) }
                // A garage door that also calls itself a plug or a blind is one all the same, and only locked or closed.
                ?.takeUnless { (_, kind) -> !kind.senses && guarding.any { (type, _) -> has(type) } }
                ?.let { (type, kind) -> gadget(type(type).first(), kind, room) }
        }.also { found -> Log.i("Istaryo", "Google Home shares ${found.size} other devices: ${found.groupingBy { it.kind }.eachCount()}") }
    }

    private suspend fun HomeDevice.gadget(type: DeviceType, kind: Kind, room: String?): Gadget {
        val takes = mutableSetOf<Act>()
        val none = Gadget(id.id, name, room, kind, takes)
        // What a sensor told before it went away is no news.
        if (kind.senses && away(listOf(type))) return none
        val power = type.trait(OnOff)
        return when (kind) {
            Kind.PLUG, Kind.OTHER, Kind.TV, Kind.CONDITIONER, Kind.FAN, Kind.PURIFIER, Kind.HOOD -> {
                val fan = type.trait(FanControl)
                val blows = kind != Kind.PLUG && fan != null
                if (power != null || (blows && kind != Kind.CONDITIONER)) takes += setOf(Act.ON, Act.OFF)
                if (blows && fan.supports(FanControl.Attribute.percentSetting)) takes += Act.LEVEL
                type.trait(MediaPlayback)?.let { media ->
                    if (media.supports(MediaPlayback.Command.Play)) takes += Act.START
                    if (media.supports(MediaPlayback.Command.Pause)) takes += Act.PAUSE
                }
                // What it cools to is only worth saying, and setting, while it cools.
                val cools = type.trait(Thermostat)?.takeIf { kind == Kind.CONDITIONER && it.systemMode == SystemModeEnum.Cool }?.occupiedCoolingSetpoint?.toInt()
                if (cools != null) takes += Act.COOL
                none.copy(on = power?.onOff ?: if (blows) fan.fanMode?.let { it != FanModeEnum.Off } else null,
                    percent = if (blows) fan.percentSetting?.toInt()?.takeIf { it in 1..100 } else null, cools = cools)
            }
            Kind.COVER -> {
                val cover = type.trait(WindowCovering) ?: return none
                takes += setOf(Act.OPEN, Act.CLOSE)
                if (cover.supports(WindowCovering.Command.StopMotion)) takes += Act.PAUSE
                if (cover.supports(WindowCovering.Command.GoToLiftPercentage)) takes += Act.LEVEL
                none.copy(percent = cover.shut()?.let { 100 - it })
            }
            Kind.VACUUM -> {
                val state = type.trait(RvcOperationalState)
                if (type.trait(RvcRunMode)?.cleans() != null) takes += Act.START
                if (state?.supports(RvcOperationalState.Command.Pause) == true) takes += Act.PAUSE
                if (state?.supports(RvcOperationalState.Command.GoHome) == true) takes += Act.DOCK
                none.copy(doing = when (state?.operationalState?.toULong()) {
                    RvcOperationalStateTrait.OperationalStateEnum.Stopped.value -> Doing.STOPPED
                    RvcOperationalStateTrait.OperationalStateEnum.Running.value -> Doing.RUNNING
                    RvcOperationalStateTrait.OperationalStateEnum.Paused.value -> Doing.PAUSED
                    RvcOperationalStateTrait.OperationalStateEnum.Error.value -> Doing.TROUBLED
                    RvcOperationalStateTrait.OperationalStateEnum.SeekingCharger.value -> Doing.RETURNING
                    RvcOperationalStateTrait.OperationalStateEnum.Charging.value -> Doing.CHARGING
                    RvcOperationalStateTrait.OperationalStateEnum.Docked.value -> Doing.DOCKED
                    else -> null
                })
            }
            Kind.WASHER, Kind.DRYER, Kind.DISHWASHER, Kind.OVEN -> {
                val state = type.trait(OperationalState)
                none.copy(on = power?.onOff, left = state?.countdownTime?.let { (it.toLong() / 60.0).roundToInt() }, doing = when (state?.operationalState) {
                    OperationalStateTrait.OperationalStateEnum.Stopped -> Doing.STOPPED
                    OperationalStateTrait.OperationalStateEnum.Running -> Doing.RUNNING
                    OperationalStateTrait.OperationalStateEnum.Paused -> Doing.PAUSED
                    OperationalStateTrait.OperationalStateEnum.Error -> Doing.TROUBLED
                    else -> null
                })
            }
            Kind.HUMIDITY -> none.copy(percent = type.trait(RelativeHumidityMeasurement)?.measuredValue?.let { (it.toInt() / 100.0).roundToInt() })
            Kind.AIR -> none.copy(air = when (type.trait(AirQuality)?.airQuality) {
                AirQualityEnum.Good -> "good"
                AirQualityEnum.Fair -> "fair"
                AirQualityEnum.Moderate -> "moderate"
                AirQualityEnum.Poor -> "poor"
                AirQualityEnum.VeryPoor -> "very poor"
                AirQualityEnum.ExtremelyPoor -> "extremely poor"
                else -> null
            })
            Kind.MOTION -> none.copy(on = type.trait(OccupancySensing)?.occupancy?.occupied)
            // A contact that touches is a closed window.
            Kind.CONTACT -> none.copy(on = type.trait(BooleanState)?.stateValue?.not())
            Kind.LEAK -> none.copy(on = type.trait(BooleanState)?.stateValue)
            Kind.SMOKE -> none.copy(on = type.trait(SmokeCoAlarm)?.let { alarm ->
                val states = listOfNotNull(alarm.smokeState, alarm.coState).filter { it != SmokeCoAlarmTrait.AlarmStateEnum.UnknownValue }
                if (states.isEmpty()) null else states.any { it != SmokeCoAlarmTrait.AlarmStateEnum.Normal }
            })
        }
    }

    override fun work(jobs: List<Job>, then: (List<Gadget>) -> Unit) = tell(jobs, { it.gadget.id }, { left -> then(left.map(Job::gadget)) }) { job ->
        val type = type(others.first { (type, kind) -> kind == job.gadget.kind && has(type) }.first).first()
        when (job.act) {
            Act.ON, Act.OFF -> {
                val power = type.trait(OnOff)
                val on = job.act == Act.ON
                if (power == null) checkNotNull(type.trait(FanControl)).update { setFanMode(if (on) FanModeEnum.On else FanModeEnum.Off) }
                else if (on) power.on() else power.off()
            }
            Act.LEVEL -> if (job.gadget.kind == Kind.COVER) checkNotNull(type.trait(WindowCovering)).goToLiftPercentage((100 - job.value!!).toUShort())
                else {
                    // One that is off may only remember the speed.
                    if (job.value!! > 0) type.trait(OnOff)?.takeIf { it.onOff == false }?.on()
                    checkNotNull(type.trait(FanControl)).update { setPercentSetting(job.value.toUByte()) }
                }
            Act.COOL -> checkNotNull(type.trait(Thermostat)).update { setOccupiedCoolingSetpoint(job.value!!.toShort()) }
            Act.OPEN -> checkNotNull(type.trait(WindowCovering)).upOrOpen()
            Act.CLOSE -> checkNotNull(type.trait(WindowCovering)).downOrClose()
            Act.START -> if (job.gadget.kind == Kind.VACUUM) type.startVacuum()
                else check(checkNotNull(type.trait(MediaPlayback)).play().status == MediaPlaybackTrait.StatusEnum.Success) { "It did not play" }
            Act.PAUSE -> when (job.gadget.kind) {
                Kind.VACUUM -> checkNotNull(type.trait(RvcOperationalState)).pause().commandResponseState.agreed()
                Kind.COVER -> checkNotNull(type.trait(WindowCovering)).stopMotion()
                else -> check(checkNotNull(type.trait(MediaPlayback)).pause().status == MediaPlaybackTrait.StatusEnum.Success) { "It did not pause" }
            }
            Act.DOCK -> checkNotNull(type.trait(RvcOperationalState)).goHome().commandResponseState.agreed()
        }
    }

    override fun guards(then: (Result<List<Guard>>) -> Unit) = answer(LIST_MS, then) {
        inRooms { room -> guarding.firstOrNull { (type, _) -> has(type) }?.let { (_, kind) -> guard(kind, room) } }
            .also { found -> Log.i("Istaryo", "Google Home shares ${found.size} locks, doors and alarm systems: ${found.groupingBy { it.kind }.eachCount()}") }
    }

    /** What guards the home may name itself several things, and tell and take something as each. */
    private suspend fun HomeDevice.guardTypes(): List<DeviceType> = guarding.filter { (type, _) -> has(type) }.map { (type, _) -> type(type).first() }

    private suspend fun HomeDevice.guard(kind: Guard.Kind, room: String?): Guard {
        val parts = guardTypes()
        val away = away(parts)
        val takes = mutableSetOf<Guard.Act>()
        if (kind == Guard.Kind.ALARM) {
            val alarm = parts.firstNotNullOfOrNull { it.trait(ArmDisarm) } ?: return Guard(id.id, name, room, kind, away = away)
            if (alarm.supports(ArmDisarm.Command.ArmDisarm)) takes += Guard.Act.ARM
            val levels = alarm.availableArmLevels?.levels.orEmpty().map { level ->
                val category = when (level.levelCategory) {
                    ArmDisarmTrait.LevelCategory.Stay -> "home"
                    ArmDisarmTrait.LevelCategory.Away -> "away"
                    ArmDisarmTrait.LevelCategory.Night -> "night"
                    ArmDisarmTrait.LevelCategory.Instant -> "instant"
                    else -> null
                }
                val named = level.levelValues.sortedBy { !it.languageCode.startsWith("en") }.flatMap { it.levelSynonym }.filter(String::isNotBlank)
                Guard.Level(level.level, (listOfNotNull(category) + named).ifEmpty { listOf(level.level) })
            }
            val on = when (alarm.armState) {
                ArmDisarmTrait.ArmState.Armed -> Guard.Alarm.ON
                ArmDisarmTrait.ArmState.Disarmed -> Guard.Alarm.OFF
                ArmDisarmTrait.ArmState.ExitCountdown -> Guard.Alarm.ARMING
                ArmDisarmTrait.ArmState.PreAlarm -> Guard.Alarm.WARNING
                ArmDisarmTrait.ArmState.Alarm -> Guard.Alarm.SOUNDING
                else -> alarm.isArmed?.let { if (it) Guard.Alarm.ON else Guard.Alarm.OFF }
            // One that says both is not said to be on, nor off.
            }.takeUnless { (it == Guard.Alarm.ON && alarm.isArmed == false) || (it == Guard.Alarm.OFF && alarm.isArmed == true) }
            return Guard(id.id, name, room, kind, takes, alarm = on, level = levels.firstOrNull { it.id == alarm.currentArmLevel }, levels = levels, away = away)
        }
        val lock = parts.firstNotNullOfOrNull { it.trait(DoorLock) }
        val bolt = parts.firstNotNullOfOrNull { it.trait(LockUnlock) }
        val door = parts.firstNotNullOfOrNull { it.trait(OpenClose) }
        val closure = parts.firstNotNullOfOrNull { it.trait(ClosureControl) }
        // One that wants its own PIN, or takes nothing from afar, is locked at the door.
        if (lock?.let { it.supports(DoorLock.Command.LockDoor) && it.actuatorEnabled != false && it.requirePinforRemoteOperation != true &&
                it.operatingMode != DoorLockTrait.OperatingModeEnum.NoRemoteLockUnlock } ?: (bolt?.supports(LockUnlock.Command.Lock) == true)) takes += Guard.Act.LOCK
        if (door?.supports(OpenClose.Command.Close) == true || closure?.supports(ClosureControl.Command.MoveTo) == true) takes += Guard.Act.CLOSE
        return Guard(id.id, name, room, kind, takes,
            // A lock that does not say how it is stays unknown, whatever its maker passes on beside it.
            bolt = if (lock != null && lock.bolt() == null) null else Guard.Bolt.of(parts.flatMap { listOf(it.trait(DoorLock)?.bolt(), it.trait(LockUnlock)?.bolt()) }),
            // A door may bring its own contact, which touches while it is closed.
            leaf = Guard.Leaf.of(parts.flatMap { listOf(it.trait(DoorLock)?.leaf(), it.trait(OpenClose)?.leaf(), it.trait(ClosureControl)?.leaf()) } +
                if (has(ContactSensorDevice)) type(ContactSensorDevice).first().takeUnless { away(listOf(it)) }?.trait(BooleanState)?.stateValue?.let { if (it) Guard.Leaf.CLOSED else Guard.Leaf.OPEN } else null),
            away = away)
    }

    /** Whether Google says that it does not reach the device or one of its [parts]. */
    private fun HomeDevice.away(parts: List<DeviceType>) = (parts.map { it.metadata.sourceConnectivity } + sourceConnectivity).any { it?.connectivityState == ConnectivityState.OFFLINE }

    private fun DoorLock.bolt() = when (lockState) {
        DoorLockTrait.DlLockState.Locked -> Guard.Bolt.LOCKED
        DoorLockTrait.DlLockState.Unlocked -> Guard.Bolt.UNLOCKED
        DoorLockTrait.DlLockState.NotFullyLocked -> Guard.Bolt.HALF
        DoorLockTrait.DlLockState.Unlatched -> Guard.Bolt.UNLATCHED
        else -> null
    }

    private fun LockUnlock.bolt() = when (lockState) {
        LockUnlockTrait.LockState.Locked -> Guard.Bolt.LOCKED
        LockUnlockTrait.LockState.Unlocked -> Guard.Bolt.UNLOCKED
        LockUnlockTrait.LockState.Jammed -> Guard.Bolt.JAMMED
        else -> null
    }

    private fun DoorLock.leaf() = when (doorState) {
        DoorLockTrait.DoorStateEnum.DoorClosed -> Guard.Leaf.CLOSED
        DoorLockTrait.DoorStateEnum.DoorOpen -> Guard.Leaf.OPEN
        DoorLockTrait.DoorStateEnum.DoorAjar -> Guard.Leaf.PARTLY
        DoorLockTrait.DoorStateEnum.DoorForcedOpen -> Guard.Leaf.FORCED
        DoorLockTrait.DoorStateEnum.DoorJammed -> Guard.Leaf.JAMMED
        else -> null
    }

    private fun OpenClose.leaf() = (openPercent ?: openState?.maxOfOrNull { it.openPercent })?.let {
        if (it <= 0.0) Guard.Leaf.CLOSED else if (it >= 100.0) Guard.Leaf.OPEN else Guard.Leaf.PARTLY
    }

    private fun ClosureControl.leaf() = when (mainState) {
        ClosureControlTrait.MainStateEnum.Moving, ClosureControlTrait.MainStateEnum.WaitingForMotion, ClosureControlTrait.MainStateEnum.Calibrating -> Guard.Leaf.MOVING
        ClosureControlTrait.MainStateEnum.Error, ClosureControlTrait.MainStateEnum.Protected, ClosureControlTrait.MainStateEnum.Disengaged,
        ClosureControlTrait.MainStateEnum.SetupRequired -> Guard.Leaf.JAMMED
        else -> when (overallCurrentState?.position?.getOrNull()) {
            null, ClosureControlTrait.CurrentPositionEnum.UnknownValue -> null
            ClosureControlTrait.CurrentPositionEnum.FullyClosed -> Guard.Leaf.CLOSED
            ClosureControlTrait.CurrentPositionEnum.FullyOpened -> Guard.Leaf.OPEN
            else -> Guard.Leaf.PARTLY
        }
    }

    override fun secure(jobs: List<Safeguard>, then: (List<Guard?>) -> Unit) {
        val after = mutableMapOf<String, Guard>()
        tell(jobs, { it.guard.id }, { then(jobs.map { after[it.guard.id] }) }) { job ->
            send(job)
            // It took the command. What it says of itself from here on is news.
            val room = job.guard.room
            after[id.id] = job.guard.copy(bolt = null, leaf = null, alarm = null, level = null)
            withTimeoutOrNull(SURE_MS) {
                guarding.filter { (type, _) -> has(type) }.map { (type, _) -> type(type) }.merge().first { _ ->
                    val now = guard(job.guard.kind, room)
                    after[id.id] = now
                    job.settled(now)
                }
            }
        }
    }

    /** The only commands for what guards the home. */
    private suspend fun HomeDevice.send(job: Safeguard) {
        val parts = guardTypes()
        when (job.act) {
            Guard.Act.LOCK -> parts.firstNotNullOfOrNull { it.trait(DoorLock) }?.lockDoor() ?: checkNotNull(parts.firstNotNullOfOrNull { it.trait(LockUnlock) }).lock("")
            Guard.Act.CLOSE -> parts.firstNotNullOfOrNull { it.trait(OpenClose)?.takeIf { door -> door.supports(OpenClose.Command.Close) } }?.close()
                ?: checkNotNull(parts.firstNotNullOfOrNull { it.trait(ClosureControl) }).moveTo { position = ClosureControlTrait.TargetPositionEnum.MoveToFullyClosed }
            Guard.Act.ARM -> checkNotNull(parts.firstNotNullOfOrNull { it.trait(ArmDisarm) }).armDisarm(true) { job.level?.let { armLevel = it.id } }
        }
    }

    /** One that paused goes on where it was. */
    private suspend fun DeviceType.startVacuum() {
        val state = trait(RvcOperationalState)
        if (state?.operationalState?.toULong() == RvcOperationalStateTrait.OperationalStateEnum.Paused.value && state.supports(RvcOperationalState.Command.Resume))
            return state.resume().commandResponseState.agreed()
        val modes = checkNotNull(trait(RvcRunMode))
        check(modes.changeToMode(checkNotNull(modes.cleans())).status.toInt() == 0) { "The vacuum did not start" }
    }

    /** The mode in which it cleans: its maker numbers them. */
    private fun RvcRunMode.cleans() = supportedModes?.firstOrNull { mode -> mode.modeTags.any { it.value.toULong() == RvcRunModeTrait.ModeTag.Cleaning.value } }?.mode

    /** A vacuum answers a command it does not follow with the reason. */
    private fun RvcOperationalStateTrait.ErrorStateStruct.agreed() =
        check(errorStateId.toULong() == RvcOperationalStateTrait.ErrorStateEnum.NoError.value) { "The vacuum did not follow" }

    /** How far it is closed, in percent. */
    private fun WindowCovering.shut() = (currentPositionLiftPercentage?.toInt() ?: currentPositionLiftPercent100ths?.let { (it.toInt() / 100.0).roundToInt() })?.takeIf { it in 0..100 }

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

    /** A light, or a plug that feeds one. */
    private suspend fun HomeDevice.light(room: String?): DeviceType? = (types + if (Light.feeds(name, room)) plugs else emptyList()).firstOrNull { has(it) }?.let { type(it).first() }

    private suspend fun HomeDevice.sounds(): DeviceType? = sounding.firstOrNull { has(it) }?.let { type(it).first() }

    private suspend fun HomeDevice.turn(room: String?, percent: Int?) {
        val type = checkNotNull(light(room))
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
        /** How long a lock or an alarm system has to say that it is locked or on. */
        const val SURE_MS = 6_000L
        const val ASK_MS = 20_000L
        const val RUN_MS = 10_000L
        /** The highest level, of a light and of a speaker. */
        const val BRIGHTEST = 254
        /** By these two an automation is known as Ranyar's own. The home's members may see it for a moment. */
        const val ASKS = "Ranyar: ask a speaker"
        const val ONCE = "Made by Ranyar to pass on what you asked Echo. It runs once and is deleted by itself."
    }
}
