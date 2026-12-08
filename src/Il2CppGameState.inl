// SPDX-License-Identifier: MIT

namespace GakuAutoTools
{
    inline void Il2CppUiProbe::ResolveGameStateSymbols()
    {
        // DMM 2026-11-08 dump: LivePlayerPresenter.get_ThreeDLive, get_ExecutionData,
        // Live3DPresenter._controller/_binder, and VLTimelineController.get_master.
        void* player = FindClass("Assembly-CSharp.dll", "Campus.Live", "LivePlayerPresenter");
        game_.live3dClass = FindClass("Assembly-CSharp.dll", "Campus.Live", "Live3DPresenter");
        game_.executionClass = FindClass("Assembly-CSharp.dll", "Campus.Live.Data", "LiveExecutionData");
        game_.binderClass = FindClass("campus-submodule.Runtime.dll", "Campus.Common.Live", "CampusLiveBinder");
        game_.timelineClass = FindClass("campus-submodule.Runtime.dll", "Campus.Common.Live", "CampusLiveTimelineController");
        void* timelineBase = FindClass("vl-unity.Runtime.dll", "VL.Timeline", "VLTimelineController");
        game_.directorClass = FindClass("UnityEngine.DirectorModule.dll", "UnityEngine.Playables", "PlayableDirector");
        game_.actorClass = FindClass("vl-unity.Runtime.dll", "VL.Core", "VLActorController");
        game_.actorDescriptorClass = FindClass("campus-submodule.Runtime.dll", "Campus.Common", "CampusActorDescriptor");
        void* object = FindClass("UnityEngine.CoreModule.dll", "UnityEngine", "Object");

        game_.livePlayerType = TypeObjectOf(player);
        game_.timelineType = TypeObjectOf(game_.timelineClass);
        if (game_.live3dClass && api_.classGetField && api_.fieldGetValueObject)
        {
            game_.controllerField = api_.classGetField(game_.live3dClass, "_controller");
            game_.binderField = api_.classGetField(game_.live3dClass, "_binder");
        }
        game_.threeDLive = FindMethod(player, "get_ThreeDLive", 0);
        game_.executionData = FindMethod(player, "get_ExecutionData", 0);
        game_.started = FindMethod(game_.executionClass, "get_IsLiveStarted", 0);
        game_.ended = FindMethod(game_.executionClass, "get_IsLiveEnded", 0);
        game_.paused = FindMethod(game_.executionClass, "get_IsPause", 0);
        game_.playing = FindMethod(game_.executionClass, "get_IsPlaying", 0);
        game_.panorama = FindMethod(game_.live3dClass, "get_IsPanoramaLive", 0);
        game_.master = FindMethod(timelineBase, "get_master", 0);
        game_.time = FindMethod(game_.directorClass, "get_time", 0);
        game_.duration = FindMethod(game_.directorClass, "get_duration", 0);
        game_.directorState = FindMethod(game_.directorClass, "get_state", 0);
        game_.liveActors = FindMethod(game_.binderClass, "get_Actors", 0);
        game_.registeredActors = FindMethod(game_.actorClass, "get_actorControllers", 0);
        game_.actorIndex = FindMethod(game_.actorClass, "get_index", 0);
        game_.actorDestroyed = FindMethod(game_.actorClass, "get_isDestroyed", 0);
        game_.actorInstanceId = FindMethod(object, "GetInstanceID", 0);
        game_.actorCharacterId = FindMethod(game_.actorDescriptorClass, "GetCharacterId", 0);
        gameStateSymbolsResolved_ = true;
    }

    inline bool Il2CppUiProbe::IsInstance(void* obj, void* klass) const
    {
        if (!obj || !klass) return false;
        void* actual = api_.objectGetClass(obj);
        return actual && (actual == klass ||
            (api_.classIsAssignableFrom && api_.classIsAssignableFrom(klass, actual)));
    }

    inline std::optional<bool> Il2CppUiProbe::ReadBoolValue(const void* method, void* obj) const
    {
        bool value = false;
        if (!obj || !Il2CppSeh::SafeUnboxBool(api_.objectUnbox, Invoke(method, obj, nullptr), value))
            return std::nullopt;
        return value;
    }

    inline Il2CppUiProbe::ActiveObject Il2CppUiProbe::FindActiveBehaviour(void* type) const
    {
        if (!type || !mObjFindObjectsOfType_ || !mBehavGetEnabled_) return {};
        void* args[]{type};
        void* array = Invoke(mObjFindObjectsOfType_, nullptr, args);
        if (!array) return {};
        const int32_t count = api_.arrayLength(array);
        const int32_t header = api_.arrayHeaderSize();
        if (count < 0 || header <= 0) return {};

        ActiveObject result{nullptr, true, false};
        for (int32_t i = 0; i < count; ++i)
        {
            void* obj = Il2CppSeh::SafeReadRefArraySlot(array, header, i);
            const auto active = ReadBoolValue(mBehavGetEnabled_, obj);
            if (!active) return {};
            if (!*active) continue;
            if (result.object) return {nullptr, true, true};
            result.object = obj;
        }
        return result;
    }

    inline const char* Il2CppUiProbe::ReadLiveState(
        void* execution, void* director, bool ambiguous, bool livePresent) const
    {
        if (ambiguous) return "unknown";
        if (!livePresent) return "inactive";
        if (execution)
        {
            const auto ended = ReadBoolValue(game_.ended, execution);
            const auto started = ReadBoolValue(game_.started, execution);
            if (ended.value_or(false)) return "ended";
            if (started && !*started) return "not_started";
            const auto paused = ReadBoolValue(game_.paused, execution);
            if (!paused) return "unknown";
            if (*paused) return "paused";
            if (ReadBoolValue(game_.playing, execution).value_or(false)) return "playing";
            return "unknown";
        }
        // DMM 2026-11-08 dump: PlayState.Playing = 1. A director alone cannot distinguish paused from stopped.
        return ReadInt(game_.directorState, director, -1) == 1 ? "playing" : "unknown";
    }

    inline void Il2CppUiProbe::WriteDirectorSeconds(
        Json::Builder& json, const char* key, const void* method, void* director) const
    {
        double seconds = 0;
        if (director && Il2CppSeh::SafeUnboxDouble(api_.objectUnbox, Invoke(method, director, nullptr), seconds))
            json.KvDouble(key, seconds);
        else
            json.KvNull(key);
    }

    inline void Il2CppUiProbe::WriteGameActors(Json::Builder& json, void* live3d) const
    {
        // DMM 2026-11-08 dump: CampusLiveBinder.get_Actors owns the Live list;
        // VLActorController.get_actorControllers exposes the wider runtime registry.
        void* binder = Il2CppSeh::SafeReadField(api_.fieldGetValueObject, game_.binderField, live3d);
        void* list = IsInstance(binder, game_.binderClass) ? Invoke(game_.liveActors, binder, nullptr) : nullptr;
        const bool liveBound = list != nullptr;
        if (!list) list = Invoke(game_.registeredActors, nullptr, nullptr);
        void* listClass = list ? api_.objectGetClass(list) : nullptr;
        const void* item = FindMethod(listClass, "get_Item", 1, 0x08); // IL2CPP_TYPE_I4
        const int count = ReadInt(FindMethod(listClass, "get_Count", 0), list, -1);
        if (!item || count < 0 || !game_.actorClass)
        {
            json.KvNull("actorSource");
            json.KvNull("actors");
            return;
        }

        json.KvString("actorSource", liveBound ? "liveBinder" : "runtimeRegistry");
        constexpr int kMaxActors = 256;
        json.KvBool("actorsTruncated", count > kMaxActors);
        json.Key("actors");
        json.BeginArray();
        for (int32_t i = 0; i < std::min(count, kMaxActors); ++i)
        {
            void* args[]{&i};
            void* actor = Invoke(item, list, args);
            if (!IsInstance(actor, game_.actorClass) || ReadBool(game_.actorDestroyed, actor, false)) continue;
            json.BeginObject();
            json.KvString("name", ReadObjectName(actor));
            const int index = ReadInt(game_.actorIndex, actor, -1);
            const int instanceId = ReadInt(game_.actorInstanceId, actor, 0);
            if (index >= 0) json.KvInt("index", index);
            if (instanceId != 0) json.KvInt("instanceId", instanceId);
            if (const auto active = ReadBoolValue(mBehavGetEnabled_, actor)) json.KvBool("active", *active);
            // DMM 2026-11-08 dump: VLActorController<T>.get_descriptor and CampusActorDescriptor.GetCharacterId.
            const void* getDescriptor = FindMethod(api_.objectGetClass(actor), "get_descriptor", 0);
            void* descriptor = Invoke(getDescriptor, actor, nullptr);
            if (IsInstance(descriptor, game_.actorDescriptorClass))
            {
                const std::string character = ReadStringObj(Invoke(game_.actorCharacterId, descriptor, nullptr));
                if (!character.empty()) json.KvString("characterId", character);
            }
            json.EndObject();
        }
        json.EndArray();
    }

    inline std::string Il2CppUiProbe::CaptureGameState()
    {
        Json::Builder json;
        json.BeginObject();
        const bool ready = IsReady();
        json.KvBool("ok", ready);
        json.KvBool("runtimeReady", ready);
        if (!ready)
        {
            json.KvString("error", "IL2CPP runtime not ready");
            json.EndObject();
            return json.Take();
        }

        if (!mSceneMgrGetActiveScene_ || !mObjFindObjectsOfType_)
        {
            std::string note;
            ResolveUnitySymbols(note);
        }
        if (!gameStateSymbolsResolved_) ResolveGameStateSymbols();

        const std::string scene = ReadActiveSceneName();
        const std::string topScreen = ReadTopScreenName();
        if (scene.empty()) json.KvNull("activeScene"); else json.KvString("activeScene", scene);
        if (topScreen.empty()) json.KvNull("topScreen"); else json.KvString("topScreen", topScreen);

        const ActiveObject player = FindActiveBehaviour(game_.livePlayerType);
        void* live3d = player.object ? Invoke(game_.threeDLive, player.object, nullptr) : nullptr;
        if (!IsInstance(live3d, game_.live3dClass)) live3d = nullptr;
        void* controller = Il2CppSeh::SafeReadField(api_.fieldGetValueObject, game_.controllerField, live3d);
        if (!IsInstance(controller, game_.timelineClass)) controller = nullptr;
        ActiveObject timeline{};
        if (!controller && !player.ambiguous && (!live3d || !game_.controllerField))
        {
            timeline = FindActiveBehaviour(game_.timelineType);
            controller = timeline.object;
        }
        const bool ambiguous = player.ambiguous || timeline.ambiguous;
        const bool livePresent = player.object || controller || ambiguous;
        const bool availabilityKnown = livePresent || (player.observed && timeline.observed);
        const auto panorama = ReadBoolValue(game_.panorama, live3d);
        if (livePresent) json.KvString("mode", panorama.value_or(false) ? "panorama_live" : "live");
        else if (!topScreen.empty()) json.KvString("mode", topScreen);
        else json.KvNull("mode");

        void* director = controller ? Invoke(game_.master, controller, nullptr) : nullptr;
        if (!IsInstance(director, game_.directorClass)) director = nullptr;
        void* execution = player.object ? Invoke(game_.executionData, player.object, nullptr) : nullptr;
        if (!IsInstance(execution, game_.executionClass)) execution = nullptr;

        json.Key("live");
        json.BeginObject();
        if (availabilityKnown) json.KvBool("present", livePresent); else json.KvNull("present");
        json.KvString("state", availabilityKnown ? ReadLiveState(execution, director, ambiguous, livePresent) : "unknown");
        if (panorama) json.KvBool("panorama", *panorama); else json.KvNull("panorama");
        WriteDirectorSeconds(json, "timelineSeconds", game_.time, director);
        WriteDirectorSeconds(json, "durationSeconds", game_.duration, director);
        const int directorState = ReadInt(game_.directorState, director, -1);
        if (directorState >= 0) json.KvInt("directorState", directorState); else json.KvNull("directorState");
        json.EndObject();

        WriteGameActors(json, live3d);
        json.EndObject();
        return json.Take();
    }
}
