#pragma once

#include <cstddef>
#include <cstdint>
#include <type_traits>

// In-process, provider-owned C++ control contract (v1).
// No Unity object, allocator, STL container, consumer-supplied callback, or
// executable payload crosses this boundary. Query this table through GakuLoader's
// service registry using ServiceName and Version.
namespace GakuMotion::control::v1
{
    inline constexpr char ServiceName[] = "gakumotion.control/v1";
    inline constexpr std::uint32_t Version = 1;
    inline constexpr std::uint32_t MaxOutstanding = 128;

    inline constexpr std::uint32_t KeyCapacity = 512;
    inline constexpr std::uint32_t TitleCapacity = 256;
    inline constexpr std::uint32_t SubtitleCapacity = 256;
    inline constexpr std::uint32_t ErrorCapacity = 160;
    inline constexpr std::uint32_t MessageCapacity = 160;
    inline constexpr std::uint32_t StageKeyCapacity = 128;
    inline constexpr std::uint32_t SceneNameCapacity = 128;
    inline constexpr std::uint32_t CharacterCapacity = 64;
    inline constexpr std::uint32_t DisplayNameCapacity = 128;
    inline constexpr std::uint32_t ShortNameCapacity = 64;
    inline constexpr std::uint32_t PhysicsBackendCapacity = 64;
    inline constexpr std::uint32_t BoneNameCapacity = 128;
    inline constexpr std::uint32_t PathCapacity = 512;

    enum class Error : std::uint32_t
    {
        Ok, Pending, Unavailable, InvalidArgument, VersionMismatch, SizeMismatch,
        Unsupported, NotFound, NotReady, Protected, StaleSession, StaleMotion,
        Busy, Failed
    };

    enum class Playback : std::uint32_t
    {
        Stopped = 0,
        Playing = 1,
        Paused = 2,
        Preview = 3
    };

    enum class ScenePreset : std::uint32_t
    {
        Native = 0,
        Green = 1,
        Blue = 2,
        Black = 3,
        White = 4,
        Gray = 5
    };

    enum class PlayMode : std::uint32_t
    {
        Once = 0,
        SingleLoop = 1,
        ListLoop = 2,
        Shuffle = 3
    };

    enum class GazeMode : std::uint32_t
    {
        Auto = 0,
        ForceOff = 1,
        DesktopOn = 2
    };

    enum class PhysicsBackend : std::uint32_t
    {
        Off = 0,
        Fallback = 1,
        Native = 2
    };

    enum class CameraMode : std::uint32_t
    {
        Track = 0,
        Hold = 1,
        Follow = 2
    };

    enum class FollowBehavior : std::uint32_t
    {
        LookAt = 0,
        FollowMove = 1
    };

    enum class CameraFollowTarget : std::uint32_t
    {
        Hips = 0,
        Chest = 1,
        Head = 2
    };

    enum class StudioFocusMode : std::uint32_t
    {
        Native = 0,
        Eyes = 1,
        Head = 2,
        FixedDistance = 3
    };

    enum class CommandKind : std::uint32_t
    {
        // Transport
        Load = 0,
        Play,
        Pause,
        Resume,
        Stop,
        Reload,
        Cycle,
        Seek,
        SeekFrame,
        StepFrame,
        Speed,
        SetVolume,
        SetPlayMode,
        // Library
        RefreshLibrary,
        // Solo / Formation
        Offset,
        FormationSelectSlot,
        FormationSwapSlots,
        FormationSetSlotOffset,
        FormationResetSlotOffset,
        FormationSaveSlotOffset,
        FormationSetSlotSource,
        // Facial
        SetFacialWeights,
        ResetFacialWeights,
        // Camera
        SetCamera,
        // Stage
        SetStage,
        ApplyStagePreset,
        SetStageLoadReplacement,
        // Bone overrides
        SetBoneOverride,
        ResetBoneOverride,
        ResetAllBoneOverrides,
        SetBoneMaster,
        ReloadBoneOverrides,
        SaveBoneOverrides,
        // Gaze
        SetGaze,
        // Studio
        SetStudio,
        ResetStudio,
        // Experiments / Physics
        SetExperiments
    };

    constexpr std::uint64_t Mask(CommandKind kind) noexcept
    {
        return static_cast<std::uint32_t>(kind) <= static_cast<std::uint32_t>(CommandKind::SetExperiments)
            ? (std::uint64_t{1} << static_cast<std::uint32_t>(kind))
            : 0;
    }
    inline constexpr std::uint64_t AllCommandsMask =
        (std::uint64_t{1} << (static_cast<std::uint32_t>(CommandKind::SetExperiments) + 1u)) - 1u;

    // Bitmask flags for Command::flags.
    inline constexpr std::uint32_t CommandFlag_None = 0u;
    inline constexpr std::uint32_t CommandFlag_Autoplay = 1u << 0;
    inline constexpr std::uint32_t CommandFlag_Save = 1u << 1;
    inline constexpr std::uint32_t CommandFlag_Reset = 1u << 2;
    inline constexpr std::uint32_t CommandFlag_Symmetrical = 1u << 3;
    inline constexpr std::uint32_t CommandFlag_SaveToGlobal = 1u << 4;

    // Partial-update field masks for Command::fieldMask (zero means apply all fields).
    inline constexpr std::uint64_t CameraField_Enabled = 1ull << 0;
    inline constexpr std::uint64_t CameraField_Mode = 1ull << 1;
    inline constexpr std::uint64_t CameraField_FollowBehavior = 1ull << 2;
    inline constexpr std::uint64_t CameraField_FollowTarget = 1ull << 3;
    inline constexpr std::uint64_t CameraField_FollowSlotIndex = 1ull << 4;
    inline constexpr std::uint64_t CameraField_FollowActor = 1ull << 5;
    inline constexpr std::uint64_t CameraField_FollowPlacementYaw = 1ull << 6;
    inline constexpr std::uint64_t CameraField_LimitToScene = 1ull << 7;
    inline constexpr std::uint64_t CameraField_BoundsMin = 1ull << 8;
    inline constexpr std::uint64_t CameraField_BoundsMax = 1ull << 9;
    inline constexpr std::uint64_t CameraField_FollowOffset = 1ull << 10;
    inline constexpr std::uint64_t CameraField_TargetOffset = 1ull << 11;
    inline constexpr std::uint64_t CameraField_VmdOffset = 1ull << 12;
    inline constexpr std::uint64_t CameraField_VmdRangeScale = 1ull << 13;
    inline constexpr std::uint64_t CameraField_VmdScaleAroundActor = 1ull << 14;
    inline constexpr std::uint64_t CameraField_FollowFactor = 1ull << 15;
    inline constexpr std::uint64_t CameraField_FollowRate = 1ull << 16;
    inline constexpr std::uint64_t CameraField_FollowFov = 1ull << 17;
    inline constexpr std::uint64_t CameraField_SrpFinalOverwriteFallback = 1ull << 18;
    inline constexpr std::uint64_t CameraField_ActorShadowExperimentMode = 1ull << 19;
    inline constexpr std::uint64_t CameraField_StudioFocusMode = 1ull << 20;
    inline constexpr std::uint64_t CameraField_StudioFocusDistance = 1ull << 21;
    inline constexpr std::uint64_t CameraField_TransformTrack = 1ull << 22;
    inline constexpr std::uint64_t CameraField_TransformFollowMove = 1ull << 23;
    inline constexpr std::uint64_t CameraField_TransformLookAt = 1ull << 24;
    inline constexpr std::uint64_t CameraField_UsePerModeTransforms = 1ull << 25;
    inline constexpr std::uint64_t CameraField_All = (1ull << 26) - 1ull;

    inline constexpr std::uint64_t StageField_HideBackground = 1ull << 0;
    inline constexpr std::uint64_t StageField_GreenScreenActive = 1ull << 1;
    inline constexpr std::uint64_t StageField_GreenScreenColor = 1ull << 2;
    inline constexpr std::uint64_t StageField_ScreenDistance = 1ull << 3;
    inline constexpr std::uint64_t StageField_ScreenScale = 1ull << 4;
    inline constexpr std::uint64_t StageField_ScreenHeightOffset = 1ull << 5;
    inline constexpr std::uint64_t StageField_OverrideCameraClear = 1ull << 6;
    inline constexpr std::uint64_t StageField_LightingEffectsEnabled = 1ull << 7;
    inline constexpr std::uint64_t StageField_CustomNodeControl = 1ull << 8;
    inline constexpr std::uint64_t StageField_StageFloorYOffset = 1ull << 9;
    inline constexpr std::uint64_t StageField_StageYawOffset = 1ull << 10;
    inline constexpr std::uint64_t StageField_StagePosXOffset = 1ull << 11;
    inline constexpr std::uint64_t StageField_StagePosZOffset = 1ull << 12;
    inline constexpr std::uint64_t StageField_All = (1ull << 13) - 1ull;

    inline constexpr std::uint64_t FacialField_Overall = 1ull << 0;
    inline constexpr std::uint64_t FacialField_Brow = 1ull << 1;
    inline constexpr std::uint64_t FacialField_Eye = 1ull << 2;
    inline constexpr std::uint64_t FacialField_Mouth = 1ull << 3;
    inline constexpr std::uint64_t FacialField_All = (1ull << 4) - 1ull;

    inline constexpr std::uint64_t GazeField_Mode = 1ull << 0;
    inline constexpr std::uint64_t GazeField_DesktopLookAtEnabled = 1ull << 1;
    inline constexpr std::uint64_t GazeField_EyeWeight = 1ull << 2;
    inline constexpr std::uint64_t GazeField_HeadWeight = 1ull << 3;
    inline constexpr std::uint64_t GazeField_BodyWeight = 1ull << 4;
    inline constexpr std::uint64_t GazeField_All = (1ull << 5) - 1ull;

    inline constexpr std::uint64_t StudioField_LightingEnabled = 1ull << 0;
    inline constexpr std::uint64_t StudioField_LightingActorStyle = 1ull << 1;
    inline constexpr std::uint64_t StudioField_LightingDecalEnabled = 1ull << 2;
    inline constexpr std::uint64_t StudioField_LightingKeyColor = 1ull << 3;
    inline constexpr std::uint64_t StudioField_LightingFillColor = 1ull << 4;
    inline constexpr std::uint64_t StudioField_LightingRimColor = 1ull << 5;
    inline constexpr std::uint64_t StudioField_LightingDecalTint = 1ull << 6;
    inline constexpr std::uint64_t StudioField_LightingKeyIntensity = 1ull << 7;
    inline constexpr std::uint64_t StudioField_LightingFillIntensity = 1ull << 8;
    inline constexpr std::uint64_t StudioField_LightingRimIntensity = 1ull << 9;
    inline constexpr std::uint64_t StudioField_LightingKeyYaw = 1ull << 10;
    inline constexpr std::uint64_t StudioField_LightingKeyPitch = 1ull << 11;
    inline constexpr std::uint64_t StudioField_LightingFillYaw = 1ull << 12;
    inline constexpr std::uint64_t StudioField_LightingFillPitch = 1ull << 13;
    inline constexpr std::uint64_t StudioField_LightingRimYaw = 1ull << 14;
    inline constexpr std::uint64_t StudioField_LightingRimPitch = 1ull << 15;
    inline constexpr std::uint64_t StudioField_LightingActorIntensity = 1ull << 16;
    inline constexpr std::uint64_t StudioField_LightingRimPower = 1ull << 17;
    inline constexpr std::uint64_t StudioField_LightingDecalIntensityScale = 1ull << 18;
    inline constexpr std::uint64_t StudioField_VideoEnabled = 1ull << 19;
    inline constexpr std::uint64_t StudioField_VideoPaused = 1ull << 20;
    inline constexpr std::uint64_t StudioField_VideoLoop = 1ull << 21;
    inline constexpr std::uint64_t StudioField_VideoDistance = 1ull << 22;
    inline constexpr std::uint64_t StudioField_VideoWidth = 1ull << 23;
    inline constexpr std::uint64_t StudioField_VideoOffsetX = 1ull << 24;
    inline constexpr std::uint64_t StudioField_VideoOffsetY = 1ull << 25;
    inline constexpr std::uint64_t StudioField_VideoPath = 1ull << 26;
    inline constexpr std::uint64_t StudioField_AllLighting = (1ull << 19) - 1ull;
    inline constexpr std::uint64_t StudioField_AllVideo = ((1ull << 27) - 1ull) & ~StudioField_AllLighting;
    inline constexpr std::uint64_t StudioField_All = (1ull << 27) - 1ull;

    inline constexpr std::uint64_t ExperimentField_SecondaryPhysicsBackend = 1ull << 0;
    inline constexpr std::uint64_t ExperimentField_BeforeQuartzExperiment = 1ull << 1;
    inline constexpr std::uint64_t ExperimentField_PreserveAnimator = 1ull << 2;
    inline constexpr std::uint64_t ExperimentField_MikuMouthFitTri = 1ull << 3;
    inline constexpr std::uint64_t ExperimentField_MikuEyeFitTri = 1ull << 4;
    inline constexpr std::uint64_t ExperimentField_MikuFitAllowUnverifiedTri = 1ull << 5;
    inline constexpr std::uint64_t ExperimentField_WaistSupport = 1ull << 6;
    inline constexpr std::uint64_t ExperimentField_MuteNativeSoundEffects = 1ull << 7;
    inline constexpr std::uint64_t ExperimentField_SelectedMouthWeight = 1ull << 8;
    inline constexpr std::uint64_t ExperimentField_All = (1ull << 9) - 1ull;

    // -------------------------------------------------------------------------
    // Supporting POD structs
    // -------------------------------------------------------------------------
    struct Vec3
    {
        float x{}, y{}, z{};
    };

    struct CameraModeTransform
    {
        Vec3 position{};
        Vec3 rotation{}; // Local Euler degrees (XYZ: Pitch, Yaw, Roll)
    };

    // Full mirror of GakuMotion::CameraSettings (GkCamera.hpp).
    // Valid ranges:
    //   mode in [0,2], followBehavior in [0,1], followTarget in [0,2], followSlotIndex >= -1,
    //   boundsMin <= boundsMax, vmdRangeScale in [0.3, 1.0],
    //   followFactor/followRate components in [0,1], followFov in [1,179],
    //   actorShadowExperimentMode in [0,2], studioFocusMode in [0,3],
    //   studioFocusDistance in [0.1, 50.0], transform rotations |deg| <= 360.
    struct CameraConfig
    {
        std::uint32_t enabled{1};
        std::uint32_t mode{0};               // CameraMode::Track
        std::uint32_t followBehavior{1};     // FollowBehavior::FollowMove
        std::uint32_t followTarget{0};       // CameraFollowTarget::Hips
        std::int32_t followSlotIndex{-1};    // -1 = all active actors; 0..N-1 = specific slot
        std::uint32_t followActor{0};
        std::uint32_t followPlacementYaw{0};
        std::uint32_t limitToScene{0};
        Vec3 boundsMin{-5.0f, 0.05f, -5.0f};
        Vec3 boundsMax{5.0f, 5.0f, 5.0f};
        Vec3 followOffset{0.0f, 0.6f, 3.0f};
        Vec3 targetOffset{0.0f, 0.4f, 0.0f};
        Vec3 vmdOffset{0.0f, 0.0f, 0.0f};
        float vmdRangeScale{1.0f};
        std::uint32_t vmdScaleAroundActor{0};
        Vec3 followFactor{1.0f, 1.0f, 1.0f};
        Vec3 followRate{0.1f, 0.1f, 0.1f};
        float followFov{45.0f};
        std::uint32_t srpFinalOverwriteFallback{0};
        std::int32_t actorShadowExperimentMode{0};
        std::uint32_t studioFocusMode{1};    // StudioFocusMode::Eyes
        float studioFocusDistance{2.0f};
        CameraModeTransform transformTrack{{0.0f, 0.0f, 0.0f}, {0.0f, 0.0f, 0.0f}};
        CameraModeTransform transformFollowMove{{0.0f, 0.6f, 3.0f}, {0.0f, 0.0f, 0.0f}};
        CameraModeTransform transformLookAt{{0.0f, 0.6f, 3.0f}, {0.0f, 0.0f, 0.0f}};
        std::uint32_t usePerModeTransforms{0};
    };

    // Visual mirror of GakuMotion::StageSettings (GkStageManager.hpp).
    struct StageVisualConfig
    {
        std::uint32_t hideBackground{0};
        std::uint32_t greenScreenActive{0};
        float greenScreenColor[4]{0.0f, 1.0f, 0.0f, 1.0f};
        float screenDistance{4.0f};
        float screenScale{35.0f};
        float screenHeightOffset{1.0f};
        std::uint32_t overrideCameraClear{0};
        std::uint32_t lightingEffectsEnabled{1};
        std::uint32_t customNodeControl{0};
        float stageFloorYOffset{0.0f};
        float stageYawOffset{0.0f};
        float stagePosXOffset{0.0f};
        float stagePosZOffset{0.0f};
    };

    // Mirror of GakuMotion::studio::Lighting (GkStageStudioSettings.hpp).
    // Colors in [0,1], intensities in [0,8] (actorIntensity [0,4], decalIntensityScale [0,10]),
    // yaw in [-180,180], pitch in [-90,90].
    struct StudioLightingConfig
    {
        std::uint32_t enabled{0};
        std::uint32_t actorStyle{1};
        std::uint32_t decalEnabled{0};
        float keyColor[3]{1.0f, 0.9f, 0.8f};
        float fillColor[3]{0.65f, 0.78f, 1.0f};
        float rimColor[3]{0.6f, 0.7f, 1.0f};
        float decalTint[3]{1.0f, 1.0f, 1.0f};
        float keyIntensity{1.4f};
        float fillIntensity{0.5f};
        float rimIntensity{1.0f};
        float keyYaw{-30.0f};
        float keyPitch{35.0f};
        float fillYaw{40.0f};
        float fillPitch{20.0f};
        float rimYaw{170.0f};
        float rimPitch{40.0f};
        float actorIntensity{1.0f};
        float rimPower{0.5f};
        float decalIntensityScale{1.0f};
    };

    // Mirror of GakuMotion::studio::Video (GkStageStudioSettings.hpp).
    // distance in [0.25,100], width in [0.1,100], offsetX/offsetY in [-50,50].
    struct StudioVideoConfig
    {
        std::uint32_t enabled{0};
        std::uint32_t paused{0};
        std::uint32_t loop{1};
        float distance{1.5f};
        float width{1.2f};
        float offsetX{0.0f};
        float offsetY{0.0f};
        char path[PathCapacity]{};
    };

    struct StudioConfig
    {
        StudioLightingConfig lighting{};
        StudioVideoConfig video{};
    };

    // Mirror of GakuMotion::FacialWeights (GkFacialAdapter.hpp); components in [0,2].
    struct FacialWeightsConfig
    {
        float overall{1.0f};
        float brow{1.0f};
        float eye{1.0f};
        float mouth{1.0f};
    };

    // -------------------------------------------------------------------------
    // Domain query structs
    // -------------------------------------------------------------------------
    struct State
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(State)};
        std::uint64_t session{};
        std::uint64_t motionGeneration{};
        std::uint64_t libraryRevision{};
        std::uint64_t formationRevision{};
        std::uint64_t actorEpoch{};
        std::uint64_t studioRevision{};
        std::uint64_t boneRevision{};
        std::uint32_t available{};
        std::uint32_t protectedContext{};
        std::uint32_t captureSuspended{};
        std::uint32_t formationActive{};
        std::uint32_t playback{};
        float time{};
        float duration{};
        std::uint32_t totalFrames{};
        float fps{};
        float speed{1.0f};
        float musicVolume{1.0f};
        std::uint32_t playMode{1};       // PlayMode::SingleLoop
        std::uint32_t physicsBackend{2}; // PhysicsBackend::Native
        std::uint32_t motionCount{};
        char loadedMotionKey[KeyCapacity]{};
        std::uint32_t cameraAvailable{};
        std::uint32_t cameraOwned{};
        std::uint32_t cameraRestorePending{};
        std::uint32_t sceneRestorePending{};
        char cameraError[ErrorCapacity]{};
        Vec3 actorOffset{};
        std::uint32_t reserved{};
    };

    struct TrackInfo
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(TrackInfo)};
        char key[KeyCapacity]{};
        char title[TitleCapacity]{};
        char subtitle[SubtitleCapacity]{};
        float durationSeconds{};
        std::uint32_t totalFrames{};
        float fps{30.0f};
        std::uint32_t isGroup{};
        std::int32_t positionCount{1};
        std::uint32_t hasAudio{};
        std::uint32_t hasCamera{};
        std::uint32_t hasFacial{};
        std::uint32_t hasCover{};
    };

    struct FormationState
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(FormationState)};
        std::uint64_t revision{1};
        std::uint64_t actorEpoch{};
        std::uint32_t active{};
        std::uint32_t available{};
        std::uint32_t verified{};
        std::uint32_t isGroupSong{};
        std::int32_t trackPositionCount{1};
        std::int32_t slotCount{1};
        std::int32_t selectedSlotIndex{0};
        std::uint32_t reserved{};
    };

    struct FormationSlot
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(FormationSlot)};
        std::uint64_t actorToken{};
        std::int32_t slotIndex{0};
        std::uint32_t occupied{};
        std::uint32_t isOverflow{};
        std::int32_t sourceSlotIndex{0};
        std::int32_t actorInstanceId{0};
        Vec3 offset{};
        float yawDegrees{};
        std::uint32_t placementDirty{};
        FacialWeightsConfig facialWeights{};
        std::uint32_t hasActorBoneOverrides{};
        std::uint32_t reserved{};
        char character[CharacterCapacity]{};
        char displayName[DisplayNameCapacity]{};
        char shortName[ShortNameCapacity]{};
        char physicsBackend[PhysicsBackendCapacity]{};
    };

    struct CameraState
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(CameraState)};
        CameraConfig config{};
        std::uint32_t available{};
        std::uint32_t owned{};
        std::uint32_t hasTrack{};
        std::uint32_t restorePending{};
        char error[ErrorCapacity]{};
    };

    struct StageState
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(StageState)};
        std::uint32_t hideBackground{0};
        std::uint32_t greenScreenActive{0};
        float greenScreenColor[4]{0.0f, 1.0f, 0.0f, 1.0f};
        float screenDistance{4.0f};
        float screenScale{35.0f};
        float screenHeightOffset{1.0f};
        std::uint32_t overrideCameraClear{0};
        std::int32_t selectedPresetIndex{0};
        std::uint32_t lightingEffectsEnabled{1};
        std::uint32_t customNodeControl{0};
        float stageFloorYOffset{0.0f};
        float stageYawOffset{0.0f};
        float stagePosXOffset{0.0f};
        float stagePosZOffset{0.0f};
        std::uint32_t restorePending{0};
        char loadReplacementKey[StageKeyCapacity]{};
        char sceneName[SceneNameCapacity]{};
    };

    struct FacialState
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(FacialState)};
        std::int32_t slotIndex{0};
        float overall{1.0f};
        float brow{1.0f};
        float eye{1.0f};
        float mouth{1.0f};
    };

    struct BoneState
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(BoneState)};
        std::uint64_t revision{};
        std::uint32_t masterEnabled{1};
        std::uint32_t effectiveCount{};
    };

    struct BoneOverrideItem
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(BoneOverrideItem)};
        std::int32_t humanoidId{-1};
        std::uint32_t enabled{1};
        std::uint32_t spaceWorld{0};
        std::uint32_t isDynamic{0};
        Vec3 eulerDeg{};
        char boneName[BoneNameCapacity]{};
    };

    struct GazeState
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(GazeState)};
        std::uint32_t mode{0};                 // GazeMode::Auto
        std::uint32_t desktopLookAtEnabled{1};
        std::uint32_t vrifyQueryAvailable{};
        std::uint32_t vrifyLiveGazeActive{};
        float eyeWeight{0.7f};
        float headWeight{0.4f};
        float bodyWeight{0.0f};
    };

    struct StudioState
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(StudioState)};
        std::uint64_t revision{1};
        StudioConfig config{};
    };

    struct ExperimentState
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(ExperimentState)};
        std::uint32_t secondaryPhysicsBackend{2}; // PhysicsBackend::Native
        std::uint32_t beforeQuartzExperiment{1};
        std::uint32_t preserveAnimator{0};
        std::int32_t mikuMouthFitTri{-1};        // -1=unset, 0=off, 1=on
        std::int32_t mikuEyeFitTri{-1};          // -1=unset, 0=off, 1=on
        std::int32_t mikuFitAllowUnverifiedTri{-1};
        std::uint32_t effectiveMikuMouthFit{1};
        std::uint32_t effectiveMikuEyeFit{1};
        std::uint32_t waistSupport{1};
        std::uint32_t muteNativeSoundEffects{1};
        float selectedMouthWeight{1.0f};
    };

    // -------------------------------------------------------------------------
    // Command payloads & command/result structs
    // -------------------------------------------------------------------------
    struct LoadPayload
    {
        char motionKey[KeyCapacity]{};
    };

    struct TransportPayload
    {
        std::int64_t frame{};
        float value{};
        std::int32_t delta{};
        std::uint32_t playMode{1}; // PlayMode::SingleLoop
        std::uint32_t reserved{};
    };

    struct FormationPayload
    {
        std::int32_t slotIndex{0};
        std::int32_t targetSlotIndex{0};
        std::int32_t sourceSlotIndex{0};
        Vec3 offset{};
        float yawDegrees{};
    };

    struct FacialPayload
    {
        std::int32_t slotIndex{-1}; // -1 = active/selected slot
        FacialWeightsConfig weights{};
    };

    struct StagePayload
    {
        StageVisualConfig visual{};
        std::int32_t presetIndex{0};
        char loadReplacementKey[StageKeyCapacity]{};
    };

    struct BonePayload
    {
        std::int32_t humanoidId{-1};
        std::uint32_t enabled{1};
        std::uint32_t spaceWorld{0};
        std::uint32_t masterEnabled{1};
        Vec3 eulerDeg{};
        char boneName[BoneNameCapacity]{};
    };

    struct GazePayload
    {
        std::uint32_t mode{0}; // GazeMode::Auto
        std::uint32_t desktopLookAtEnabled{1};
        float eyeWeight{0.7f};
        float headWeight{0.4f};
        float bodyWeight{0.0f};
    };

    struct ExperimentsPayload
    {
        std::uint32_t secondaryPhysicsBackend{2}; // PhysicsBackend::Native
        std::uint32_t beforeQuartzExperiment{1};
        std::uint32_t preserveAnimator{0};
        std::int32_t mikuMouthFitTri{-1};
        std::int32_t mikuEyeFitTri{-1};
        std::int32_t mikuFitAllowUnverifiedTri{-1};
        std::uint32_t waistSupport{1};
        std::uint32_t muteNativeSoundEffects{1};
        float selectedMouthWeight{1.0f};
    };

    // Start from Command{} and copy revision/session tokens from fresh query snapshots.
    struct Command
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(Command)};
        std::uint64_t session{};
        std::uint64_t motionGeneration{};
        std::uint64_t libraryRevision{};
        std::uint64_t formationRevision{};
        std::uint64_t actorEpoch{};
        std::uint64_t fieldMask{};
        CommandKind kind{CommandKind::Stop};
        std::uint32_t flags{CommandFlag_None};

        LoadPayload load{};
        TransportPayload transport{};
        Vec3 offset{};
        FormationPayload formation{};
        FacialPayload facial{};
        CameraConfig camera{};
        StagePayload stage{};
        BonePayload bone{};
        GazePayload gaze{};
        StudioConfig studio{};
        ExperimentsPayload experiments{};
    };

    struct Result
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(Result)};
        std::uint64_t ticket{};
        Error status{Error::Pending};
        std::uint32_t reserved{};
        char message[MessageCapacity]{}; // UTF-8 diagnostic; use status for program logic.
    };

    // All functions may be called from any thread. Queries copy a synchronized
    // snapshot and never invoke Unity. Mutations are queued via submit and
    // drained on the Unity main thread; poll until terminal, then release.
    struct Api
    {
        std::uint32_t apiVersion{Version};
        std::uint32_t structSize{sizeof(Api)};
        Error (*getState)(std::uint32_t outputSize, State* output){};
        Error (*getTrack)(std::uint64_t libraryRevision, std::uint32_t index,
            std::uint32_t outputSize, TrackInfo* output){};
        Error (*getFormation)(std::uint32_t outputSize, FormationState* output){};
        Error (*getFormationSlot)(std::uint64_t formationRevision, std::uint32_t slotIndex,
            std::uint32_t outputSize, FormationSlot* output){};
        Error (*getCamera)(std::uint32_t outputSize, CameraState* output){};
        Error (*getStage)(std::uint32_t outputSize, StageState* output){};
        Error (*getFacial)(std::int32_t slotIndex, std::uint32_t outputSize, FacialState* output){};
        Error (*getBoneState)(std::uint32_t outputSize, BoneState* output){};
        Error (*getBoneOverride)(std::uint64_t boneRevision, std::uint32_t index,
            std::uint32_t outputSize, BoneOverrideItem* output){};
        Error (*getBoneByHumanoidId)(std::int32_t humanoidId, std::uint32_t outputSize,
            BoneOverrideItem* output){};
        Error (*getGaze)(std::uint32_t outputSize, GazeState* output){};
        Error (*getStudio)(std::uint32_t outputSize, StudioState* output){};
        Error (*getExperiments)(std::uint32_t outputSize, ExperimentState* output){};
        Error (*submit)(const Command* command, std::uint64_t* ticket){};
        Error (*poll)(std::uint64_t ticket, std::uint32_t outputSize, Result* output){};
        Error (*release)(std::uint64_t ticket){};
    };

    // -------------------------------------------------------------------------
    // Contract layout invariants (standard-layout, trivially-copyable, native x64)
    // -------------------------------------------------------------------------
    static_assert(std::is_standard_layout_v<Vec3> && std::is_trivially_copyable_v<Vec3>);
    static_assert(std::is_standard_layout_v<CameraModeTransform> && std::is_trivially_copyable_v<CameraModeTransform>);
    static_assert(std::is_standard_layout_v<CameraConfig> && std::is_trivially_copyable_v<CameraConfig>);
    static_assert(std::is_standard_layout_v<StageVisualConfig> && std::is_trivially_copyable_v<StageVisualConfig>);
    static_assert(std::is_standard_layout_v<StudioLightingConfig> && std::is_trivially_copyable_v<StudioLightingConfig>);
    static_assert(std::is_standard_layout_v<StudioVideoConfig> && std::is_trivially_copyable_v<StudioVideoConfig>);
    static_assert(std::is_standard_layout_v<StudioConfig> && std::is_trivially_copyable_v<StudioConfig>);
    static_assert(std::is_standard_layout_v<FacialWeightsConfig> && std::is_trivially_copyable_v<FacialWeightsConfig>);

    static_assert(std::is_standard_layout_v<State> && std::is_trivially_copyable_v<State>);
    static_assert(std::is_standard_layout_v<TrackInfo> && std::is_trivially_copyable_v<TrackInfo>);
    static_assert(std::is_standard_layout_v<FormationState> && std::is_trivially_copyable_v<FormationState>);
    static_assert(std::is_standard_layout_v<FormationSlot> && std::is_trivially_copyable_v<FormationSlot>);
    static_assert(std::is_standard_layout_v<CameraState> && std::is_trivially_copyable_v<CameraState>);
    static_assert(std::is_standard_layout_v<StageState> && std::is_trivially_copyable_v<StageState>);
    static_assert(std::is_standard_layout_v<FacialState> && std::is_trivially_copyable_v<FacialState>);
    static_assert(std::is_standard_layout_v<BoneState> && std::is_trivially_copyable_v<BoneState>);
    static_assert(std::is_standard_layout_v<BoneOverrideItem> && std::is_trivially_copyable_v<BoneOverrideItem>);
    static_assert(std::is_standard_layout_v<GazeState> && std::is_trivially_copyable_v<GazeState>);
    static_assert(std::is_standard_layout_v<StudioState> && std::is_trivially_copyable_v<StudioState>);
    static_assert(std::is_standard_layout_v<ExperimentState> && std::is_trivially_copyable_v<ExperimentState>);

    static_assert(std::is_standard_layout_v<LoadPayload> && std::is_trivially_copyable_v<LoadPayload>);
    static_assert(std::is_standard_layout_v<TransportPayload> && std::is_trivially_copyable_v<TransportPayload>);
    static_assert(std::is_standard_layout_v<FormationPayload> && std::is_trivially_copyable_v<FormationPayload>);
    static_assert(std::is_standard_layout_v<FacialPayload> && std::is_trivially_copyable_v<FacialPayload>);
    static_assert(std::is_standard_layout_v<StagePayload> && std::is_trivially_copyable_v<StagePayload>);
    static_assert(std::is_standard_layout_v<BonePayload> && std::is_trivially_copyable_v<BonePayload>);
    static_assert(std::is_standard_layout_v<GazePayload> && std::is_trivially_copyable_v<GazePayload>);
    static_assert(std::is_standard_layout_v<ExperimentsPayload> && std::is_trivially_copyable_v<ExperimentsPayload>);

    static_assert(std::is_standard_layout_v<Command> && std::is_trivially_copyable_v<Command>);
    static_assert(std::is_standard_layout_v<Result> && std::is_trivially_copyable_v<Result>);
    static_assert(std::is_standard_layout_v<Api> && std::is_trivially_copyable_v<Api>);

    static_assert(sizeof(Vec3) == 12 && sizeof(CameraModeTransform) == 24);
    static_assert(sizeof(CameraConfig) == 220 && sizeof(StageVisualConfig) == 64);
    static_assert(sizeof(StudioLightingConfig) == 108 && sizeof(StudioVideoConfig) == 540);
    static_assert(sizeof(StudioConfig) == 648 && sizeof(FacialWeightsConfig) == 16);

    static_assert(sizeof(State) == 824 && sizeof(TrackInfo) == 1068);
    static_assert(sizeof(FormationState) == 56 && sizeof(FormationSlot) == 400);
    static_assert(sizeof(CameraState) == 404 && sizeof(StageState) == 336);
    static_assert(sizeof(FacialState) == 28 && sizeof(BoneState) == 24);
    static_assert(sizeof(BoneOverrideItem) == 164 && sizeof(GazeState) == 36);
    static_assert(sizeof(StudioState) == 664 && sizeof(ExperimentState) == 52);

    static_assert(sizeof(LoadPayload) == 512 && sizeof(TransportPayload) == 24);
    static_assert(sizeof(FormationPayload) == 28 && sizeof(FacialPayload) == 20);
    static_assert(sizeof(StagePayload) == 196 && sizeof(BonePayload) == 156);
    static_assert(sizeof(GazePayload) == 20 && sizeof(ExperimentsPayload) == 36);

    static_assert(sizeof(Command) == 1936 && sizeof(Result) == 184);
    static_assert(sizeof(void*) != 8 || sizeof(Api) == 136);

    static_assert(offsetof(State, apiVersion) == 0 && offsetof(State, structSize) == 4 && offsetof(State, session) == 8);
    static_assert(offsetof(TrackInfo, apiVersion) == 0 && offsetof(TrackInfo, structSize) == 4);
    static_assert(offsetof(FormationState, apiVersion) == 0 && offsetof(FormationState, structSize) == 4 && offsetof(FormationState, revision) == 8);
    static_assert(offsetof(FormationSlot, apiVersion) == 0 && offsetof(FormationSlot, structSize) == 4 && offsetof(FormationSlot, actorToken) == 8);
    static_assert(offsetof(CameraState, apiVersion) == 0 && offsetof(CameraState, structSize) == 4);
    static_assert(offsetof(StageState, apiVersion) == 0 && offsetof(StageState, structSize) == 4);
    static_assert(offsetof(FacialState, apiVersion) == 0 && offsetof(FacialState, structSize) == 4);
    static_assert(offsetof(BoneState, apiVersion) == 0 && offsetof(BoneState, structSize) == 4 && offsetof(BoneState, revision) == 8);
    static_assert(offsetof(BoneOverrideItem, apiVersion) == 0 && offsetof(BoneOverrideItem, structSize) == 4);
    static_assert(offsetof(GazeState, apiVersion) == 0 && offsetof(GazeState, structSize) == 4);
    static_assert(offsetof(StudioState, apiVersion) == 0 && offsetof(StudioState, structSize) == 4 && offsetof(StudioState, revision) == 8);
    static_assert(offsetof(ExperimentState, apiVersion) == 0 && offsetof(ExperimentState, structSize) == 4);
    static_assert(offsetof(Command, apiVersion) == 0 && offsetof(Command, structSize) == 4 && offsetof(Command, session) == 8);
    static_assert(offsetof(Command, load) == 64 && offsetof(Command, transport) == 576 && offsetof(Command, studio) == 1252);
    static_assert(offsetof(Result, apiVersion) == 0 && offsetof(Result, structSize) == 4 && offsetof(Result, ticket) == 8);
    static_assert(offsetof(Api, apiVersion) == 0 && offsetof(Api, structSize) == 4);
} // namespace GakuMotion::control::v1
