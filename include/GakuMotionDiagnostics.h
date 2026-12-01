// SPDX-License-Identifier: MIT
#pragma once

#include <stdint.h>
#include "GakuPlugin.h"
#include "GakuPhysicsDiagnostics.h"
#include "GakuFaceDiagnostics.h"
#include "GakuBurstBridge.h"

#ifdef __cplusplus
extern "C" {
#endif

#define GAKU_SERVICE_MOTION_DIAGNOSTICS "gakumotion.diagnostics/v1"
#define GAKU_MOTION_DIAGNOSTICS_VERSION 1u

typedef struct GakuMotionCameraSampleV1 {
    uint32_t abiVersion;
    uint32_t structSize;
    /* CameraFrame output */
    uint32_t hasOutput;
    uint32_t orthographic;
    float position[3];
    float rotation[4]; /* xyzw quaternion */
    float fov;
    float orthographicSize;
    /* CameraProjectionSample */
    uint32_t hasProjection;
    uint32_t physical;
    float focalLengthMm;
    float sensorWidthMm;
    float sensorHeightMm;
    float gateFittedFov;
    float projectionFov;
    /* CameraFocusSample */
    uint32_t hasFocus;
    uint32_t focusLocked;
    uint32_t focusOverrideState;
    float targetDepth;
    float profileDepth;
    float aperture;
} GakuMotionCameraSampleV1;

typedef struct GakuMotionPhysicsDiagSlotV1 {
    uint32_t abiVersion;
    uint32_t structSize;
    uint32_t slotIndex;
    uint32_t occupied;
    uint32_t available;
    uint32_t reserved;
    uint64_t actorToken;
    char character[64];
    char displayName[128];
    char physicsBackend[64];
    char reason[128];
    GakuPhysicsDiagnosticSnapshot snapshot;
} GakuMotionPhysicsDiagSlotV1;

typedef struct GakuMotionPhysicsDiagSummaryV1 {
    uint32_t abiVersion;
    uint32_t structSize;
    uint32_t available;
    uint32_t formationActive;
    int32_t selectedSlotIndex;
    int32_t primarySlotIndex;
    uint32_t slotCount;
    uint32_t reserved;
    char reason[128];
    GakuPhysicsDiagnosticSnapshot primary;
} GakuMotionPhysicsDiagSummaryV1;

typedef struct GakuMotionFaceDiagQueryV1 {
    uint32_t abiVersion;
    uint32_t structSize;
    int32_t slotIndex; /* -1 = active/selected actor, >= 0 = specific slot */
    uint32_t onlyActive;
    uint32_t onlyDiff;
    float eps;
    uint32_t limit;
    char filter[GAKU_FACE_NAME_BYTES];
} GakuMotionFaceDiagQueryV1;

typedef struct GakuMotionFaceDiagHeaderV1 {
    uint32_t abiVersion;
    uint32_t structSize;
    uint32_t available;
    uint32_t status; /* GakuFaceDiagnosticStatus */
    uint32_t totalChannelCount;
    uint32_t matchedCount;
    uint32_t emittedCount;
    uint32_t truncated;
    uint64_t sequence;
    uint64_t actor;
    uint64_t model;
    uint64_t qpcTicks;
    float clipTime;
    int32_t playbackState;
    int32_t unityFrame;
    int32_t resolvedSlotIndex;
    char reason[128];
} GakuMotionFaceDiagHeaderV1;

typedef struct GakuMotionBurstSlotV1 {
    uint32_t abiVersion;
    uint32_t structSize;
    uint32_t slotIndex;
    uint32_t faulted;
    uint32_t outstanding;
    int32_t minimumFrame;
    uint64_t token;
    uint64_t actor;
    char reason[128];
    GbbStatus status;
    GbbPerf perf;
} GakuMotionBurstSlotV1;

typedef struct GakuMotionBurstSummaryV1 {
    uint32_t abiVersion;
    uint32_t structSize;
    uint32_t available;
    uint32_t multiMode;
    uint32_t beforeQuartz;
    uint32_t sleeveDiagnostics;
    int32_t requestedBackend;
    int32_t actualBackend;
    uint32_t multiHasCaptureInput;
    uint32_t singleHasCaptureInput;
    uint32_t multiSlotCount;
    uint32_t reserved;
    char primaryReason[128];
    char multiReason[128];
    char singleReason[128];
    GbbStatus primaryStatus;
    GbbPerf primaryPerf;
    GbbStatus singleStatus;
    GbbPerf singlePerf;
} GakuMotionBurstSummaryV1;

typedef struct GakuMotionDiagnosticsServiceV1 {
    uint32_t abiVersion;
    uint32_t structSize;
    void* context;
    /* Main-thread read of current camera output, projection, and focus samples. */
    GakuStatus (*readCameraSample)(void* context, GakuMotionCameraSampleV1* output);
    /* Read physics diagnostics summary (solo or active formation primary). */
    GakuStatus (*getPhysicsSummary)(void* context, GakuMotionPhysicsDiagSummaryV1* output);
    /* Read physics diagnostics for a specific formation slot index. */
    GakuStatus (*getPhysicsSlot)(void* context, uint32_t slotIndex, GakuMotionPhysicsDiagSlotV1* output);
    /* Main-thread read of filtered facial channel diagnostics. Pass channelCapacity=0 /
       channels=NULL to query header counts only. */
    GakuStatus (*readFaceDiagnostics)(void* context, const GakuMotionFaceDiagQueryV1* query,
        GakuMotionFaceDiagHeaderV1* header, uint32_t channelCapacity, GakuFaceChannelDiagnostic* channels);
    /* Read GakuBurstBridge summary (multi-context primary + single fallback). */
    GakuStatus (*getBurstSummary)(void* context, GakuMotionBurstSummaryV1* output);
    /* Read GakuBurstBridge diagnostics for a specific multi-context slot index. */
    GakuStatus (*getBurstSlot)(void* context, uint32_t slotIndex, GakuMotionBurstSlotV1* output);
    /* Main-thread trace dump. Pass absoluteFile=NULL to use default diagnostics path;
       outUtf8Path (optional) receives the UTF-8 path written. */
    GakuStatus (*dumpBurstTrace)(void* context, const wchar_t* absoluteFile,
        uint32_t outPathCapacity, char* outUtf8Path);
} GakuMotionDiagnosticsServiceV1;

#ifdef __cplusplus
}
#endif
