using System;
using System.Collections.Generic;
using System.Linq;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using Engine.Source.Components;
using HarmonyLib;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Pathologic2KlaraIsNotABoy
{
    // Klara (the Changeling) gets a slightly softened face: lower brow ridge, brows a little higher and arched, eyes and
    // the area under them a little forward, jaw a little narrower (made in Blender as shape keys on the game mesh).
    // Variant v11; the key switches between it and the original face (the data format can hold several variants).
    //
    // Every Changeling prefab (the NPC, the bloody-hands and messenger versions, the cutscene copies) shares the same
    // meshes Skin, Eyes and Hair (eyelashes) from sharedassets0.assets. They are readable, so the mod copies each one
    // once and moves the changed vertices (positions, normals, tangents from the embedded KlaraFaceData.bin.gz, built
    // by tools/build-face-data.py). Bones, weights and the face rig stay the game's, so animation works as before.
    //
    // Models are caught when the game instantiates a prefab through UnityFactory.Instantiate (NPC models and
    // blueprints, cutscenes included) and in DynamicModelComponent.SetGameObject; the toggle key also scans the scene.
    [BepInPlugin(Guid, Name, Version)]
    public sealed class Plugin : BaseUnityPlugin
    {
        public const string Guid = "pathologic2.klaraisnotaboy";
        public const string Name = "Pathologic 2 Klara Is Not a Boy";
        public const string Version = "1.0.0";

        internal static ManualLogSource Log;
        internal static ConfigEntry<string> Face;
        internal static readonly string[] FaceOptions = { "v11", "Original" };
        internal static ConfigEntry<KeyboardShortcut> ToggleKey;
        internal static ConfigEntry<bool> ShowMessages;
        internal static ConfigEntry<string> HairStyle;
        // what the toggle key cycles through: the edited face with each hair style, then the game's face
        internal static readonly string[] HairOptions =
            { "Capella", "Martha", "NataOriginal", "NataOriginalWisps", "Pixie", "PixieWisps", "PixieSideFringe", "None" };
        internal static ConfigEntry<bool> VerboseLog;

        private static string osdText;
        private static float osdUntil;
        private static GUIStyle osdStyle;

        private void Awake()
        {
            Log = Logger;
            Face = Config.Bind("1. Main", "Face", "v11", new ConfigDescription(
                "Klara's face. v11: softened. Original: the game's face.",
                new AcceptableValueList<string>(FaceOptions)));
            ToggleKey = Config.Bind("1. Main", "ToggleKey", new KeyboardShortcut(KeyCode.Alpha8),
                "Key that cycles in game: edited face with hair, edited face without hair, the original face. Also looks for Klara models in the scene that were not caught yet.");
            HairStyle = Config.Bind("1. Main", "HairStyle", "Capella", new ConfigDescription(
                "Haircut under the cap, shown with the edited face. Capella: a chin-length bob modelled for Klara with the hair strands of Capella. Martha: the messy layered bob of Martha (a townswoman) fitted to Klara and shortened to the chin. NataOriginal: Nata's own short hair fitted to Klara; NataOriginalWisps: the same with wisps on the forehead. Pixie: a short cut modelled with Nata's hair strands; PixieWisps, PixieSideFringe: the same with wisps on the forehead or a side-swept fringe. None: no hair.",
                new AcceptableValueList<string>(HairOptions)));
            ShowMessages = Config.Bind("1. Main", "ShowMessages", true, "Show an on-screen message when toggling.");
            VerboseLog = Config.Bind("2. Debug", "VerboseLog", false, "Log every renderer that gets the edited mesh.");
            Face.SettingChanged += (s, e) => Faces.ApplyAll();

            if (!Faces.LoadData())
            {
                enabled = false;
                return;
            }
            KlaraHair.Load();
            int patched = Patches.Apply(new Harmony(Guid));
            if (patched == 0)
            {
                Log.LogError("No hook could be patched: Klara is only found with the toggle key.");
            }
            Log.LogInfo($"{Name} {Version}: Face={Face.Value}, HairStyle={HairStyle.Value}, ToggleKey={ToggleKey.Value}, hooks patched {patched} of 2");

            // Warm-up, so that the first frame with Klara does not pay for it: the chosen haircut's mesh and textures
            // now, the edited copies of her face meshes as soon as the game has them loaded (tried now and on the
            // first scene loads: the boot scene and the main menu; not later, the scan walks all loaded meshes).
            KlaraHair.PrepareAssets(HairStyle.Value);
            HairStyle.SettingChanged += (s, e) => KlaraHair.PrepareAssets(HairStyle.Value);
            if (!Faces.WarmUp())
            {
                SceneManager.sceneLoaded += OnSceneLoaded;
            }
        }

        private int warmUpTries;

        private void OnSceneLoaded(Scene scene, LoadSceneMode mode)
        {
            if (Faces.WarmUp() || ++warmUpTries >= 3 || Faces.Count > 0)
            {
                SceneManager.sceneLoaded -= OnSceneLoaded;
            }
        }

        private void Update()
        {
            KlaraHair.Sync();
            if (IsPressed(ToggleKey.Value))
            {
                int found = Faces.ScanScene();
                // states: edited face + each hair option (None last: no hair), then the original face
                int styles = HairOptions.Length;
                int cur = Face.Value == "Original" ? styles : Array.IndexOf(HairOptions, HairStyle.Value);
                int next = cur < 0 || cur >= styles ? 0 : cur + 1;
                if (next == styles)
                {
                    Face.Value = "Original"; // SettingChanged applies it
                }
                else
                {
                    HairStyle.Value = HairOptions[next];
                    Face.Value = "v11";
                }
                string what = Face.Value == "Original" ? "original face"
                    : HairStyle.Value == "None" ? $"face {Face.Value}, no hair" : $"face {Face.Value} + {HairStyle.Value} hair";
                string text = $"Klara: {what} ({Faces.Count} model parts{(found > 0 ? $", {found} new" : "")})";
                Log.LogInfo(text);
                osdText = text;
                osdUntil = Time.unscaledTime + 2.5f;
            }
        }

        // BepInEx's KeyboardShortcut.IsDown() does not fire while any unrelated key is held (WASD, Shift while running).
        private static bool IsPressed(KeyboardShortcut shortcut)
        {
            if (shortcut.MainKey == KeyCode.None || !Input.GetKeyDown(shortcut.MainKey))
            {
                return false;
            }
            foreach (KeyCode modifier in shortcut.Modifiers)
            {
                if (!Input.GetKey(modifier))
                {
                    return false;
                }
            }
            return true;
        }

        private void OnGUI()
        {
            if (osdText == null || Time.unscaledTime > osdUntil || !ShowMessages.Value)
            {
                return;
            }
            GUI.depth = -1000;
            if (osdStyle == null)
            {
                osdStyle = new GUIStyle(GUI.skin.label) { fontSize = 22, fontStyle = FontStyle.Bold };
            }
            var rect = new Rect(24, 64, 900, 40);
            osdStyle.normal.textColor = Color.black;
            GUI.Label(new Rect(rect.x + 2, rect.y + 2, rect.width, rect.height), osdText, osdStyle);
            osdStyle.normal.textColor = Color.white;
            GUI.Label(rect, osdText, osdStyle);
        }
    }

    internal static class Patches
    {
        // Each hook is patched on its own, so one failing does not disable the other.
        public static int Apply(Harmony harmony)
        {
            int ok = 0;
            // UnityFactory has Instantiate(GameObject, string) and the generic Instantiate<T>(GameObject, string): take
            // the non-generic one explicitly.
            MethodInfo instantiate = typeof(UnityFactory).GetMethods(BindingFlags.Public | BindingFlags.Static)
                .FirstOrDefault(m => m.Name == "Instantiate" && !m.IsGenericMethodDefinition && m.ReturnType == typeof(GameObject)
                                     && m.GetParameters().Select(p => p.ParameterType).SequenceEqual(new[] { typeof(GameObject), typeof(string) }));
            ok += Patch(harmony, instantiate, nameof(InstantiatePostfix), "UnityFactory.Instantiate");
            ok += Patch(harmony, AccessTools.Method(typeof(DynamicModelComponent), "SetGameObject"), nameof(SetGameObjectPostfix), "DynamicModelComponent.SetGameObject");
            return ok;
        }

        private static int Patch(Harmony harmony, MethodInfo target, string postfix, string label)
        {
            try
            {
                if (target == null)
                {
                    throw new Exception("method not found");
                }
                harmony.Patch(target, postfix: new HarmonyMethod(typeof(Patches), postfix));
                return 1;
            }
            catch (Exception e)
            {
                Plugin.Log.LogError($"Could not patch {label}: {e.Message}");
                return 0;
            }
        }

        private static void InstantiatePostfix(GameObject __result)
        {
            Faces.TryApply(__result);
        }

        private static void SetGameObjectPostfix(GameObject go)
        {
            Faces.TryApply(go);
        }
    }

    internal static class Faces
    {
        private const string ResourceName = "KlaraFaceData.bin.gz";

        private sealed class Part
        {
            public string Name;
            public int VertexCount;
            public int[] Index;
            public Vector3[] Original, Position, Normal;
            public Vector4[] Tangent;
        }

        private sealed class Tracked
        {
            public SkinnedMeshRenderer Renderer;
            public Mesh Original;
            public Dictionary<string, Mesh> Edited; // variant -> edited copy
        }

        // variant -> mesh name -> changed vertices
        private static readonly Dictionary<string, Dictionary<string, Part>> variants = new Dictionary<string, Dictionary<string, Part>>();
        private static readonly Dictionary<string, Mesh> edited = new Dictionary<string, Mesh>(); // variant + game mesh id -> edited copy (null: rejected)
        private static readonly List<Tracked> tracked = new List<Tracked>();
        private static readonly List<SkinnedMeshRenderer> buffer = new List<SkinnedMeshRenderer>();

        public static int Count
        {
            get
            {
                tracked.RemoveAll(t => t.Renderer == null);
                return tracked.Count;
            }
        }

        public static bool LoadData()
        {
            try
            {
                using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(ResourceName))
                {
                    if (s == null)
                    {
                        throw new Exception("embedded data missing");
                    }
                    using (var gz = new GZipStream(s, CompressionMode.Decompress))
                    using (var r = new BinaryReader(gz))
                    {
                        if (new string(r.ReadChars(4)) != "KFD2")
                        {
                            throw new Exception("embedded data has an unknown format");
                        }
                        int nv = r.ReadInt32();
                        for (int v = 0; v < nv; v++)
                        {
                            var parts = new Dictionary<string, Part>();
                            variants[ReadString(r)] = parts;
                            int n = r.ReadInt32();
                            for (int p = 0; p < n; p++)
                            {
                                var part = new Part
                                {
                                    Name = ReadString(r),
                                    VertexCount = r.ReadInt32(),
                                };
                                int c = r.ReadInt32();
                                part.Index = new int[c];
                                part.Original = new Vector3[c]; part.Position = new Vector3[c]; part.Normal = new Vector3[c];
                                part.Tangent = new Vector4[c];
                                for (int i = 0; i < c; i++)
                                {
                                    part.Index[i] = r.ReadInt32();
                                    part.Original[i] = new Vector3(r.ReadSingle(), r.ReadSingle(), r.ReadSingle());
                                    part.Position[i] = new Vector3(r.ReadSingle(), r.ReadSingle(), r.ReadSingle());
                                    part.Normal[i] = new Vector3(r.ReadSingle(), r.ReadSingle(), r.ReadSingle());
                                    part.Tangent[i] = new Vector4(r.ReadSingle(), r.ReadSingle(), r.ReadSingle(), r.ReadSingle());
                                }
                                parts[part.Name] = part;
                            }
                        }
                    }
                }
                foreach (string v in Plugin.FaceOptions)
                {
                    if (v != "Original" && !variants.ContainsKey(v))
                    {
                        throw new Exception("variant " + v + " missing in the embedded data");
                    }
                }
                return true;
            }
            catch (Exception e)
            {
                Plugin.Log.LogError("Klara face data could not be read, mod inactive: " + e.Message);
                return false;
            }
        }

        private static string ReadString(BinaryReader r)
        {
            return System.Text.Encoding.UTF8.GetString(r.ReadBytes(r.ReadInt32()));
        }

        // The mesh the renderer should show for the current Face setting.
        private static Mesh Current(Tracked t)
        {
            return t.Edited.TryGetValue(Plugin.Face.Value, out Mesh m) && m != null ? m : t.Original;
        }

        public static void TryApply(GameObject go)
        {
            if (go == null)
            {
                return;
            }
            try
            {
                buffer.Clear();
                go.GetComponentsInChildren(true, buffer);
                foreach (SkinnedMeshRenderer r in buffer)
                {
                    Handle(r);
                }
            }
            catch (Exception e)
            {
                Plugin.Log.LogError("Klara face swap failed: " + e);
            }
        }

        // Makes the edited copies of Klara's meshes before any Klara is created, if the game already has the meshes
        // loaded (they are in sharedassets0.assets). True when every part of every variant was found.
        public static bool WarmUp()
        {
            var sw = System.Diagnostics.Stopwatch.StartNew();
            var found = new HashSet<string>();
            int need = 0;
            foreach (Dictionary<string, Part> parts in variants.Values)
            {
                need += parts.Count;
            }
            try
            {
                foreach (Mesh m in Resources.FindObjectsOfTypeAll<Mesh>())
                {
                    string name = m.name;
                    foreach (KeyValuePair<string, Dictionary<string, Part>> v in variants)
                    {
                        if (v.Value.TryGetValue(name, out Part part) && m.vertexCount == part.VertexCount
                            && GetEdited(m, v.Key, part) != null)
                        {
                            found.Add(v.Key + "|" + name);
                        }
                    }
                }
            }
            catch (Exception e)
            {
                Plugin.Log.LogError("Klara face warm-up failed: " + e.Message);
                return true; // do not try again
            }
            Plugin.Log.LogInfo($"Klara face warm-up: {found.Count} of {need} meshes ready ({sw.Elapsed.TotalMilliseconds:F1} ms)");
            return found.Count >= need;
        }

        // Catches models placed in scenes or created some other way. Called from the toggle key only.
        public static int ScanScene()
        {
            int before = Count;
            foreach (SkinnedMeshRenderer r in UnityEngine.Object.FindObjectsOfType<SkinnedMeshRenderer>(true))
            {
                Handle(r);
            }
            return Count - before;
        }

        public static void ApplyAll()
        {
            tracked.RemoveAll(t => t.Renderer == null);
            foreach (Tracked t in tracked)
            {
                t.Renderer.sharedMesh = Current(t);
            }
        }

        private static void Handle(SkinnedMeshRenderer r)
        {
            Mesh m = r.sharedMesh;
            if (m == null)
            {
                return;
            }
            foreach (Tracked t in tracked)
            {
                if (t.Renderer == r)
                {
                    return;
                }
            }
            var copies = new Dictionary<string, Mesh>();
            foreach (KeyValuePair<string, Dictionary<string, Part>> v in variants)
            {
                if (!v.Value.TryGetValue(m.name, out Part part) || m.vertexCount != part.VertexCount)
                {
                    return;
                }
                Mesh e = GetEdited(m, v.Key, part);
                if (e == null)
                {
                    return;
                }
                copies[v.Key] = e;
            }
            var tr = new Tracked { Renderer = r, Original = m, Edited = copies };
            tracked.Add(tr);
            r.sharedMesh = Current(tr);
            if (m.name == "Skin")
            {
                KlaraHair.Attach(r, m);
            }
            if (Plugin.VerboseLog.Value)
            {
                Plugin.Log.LogInfo($"Klara face: {Path(r.transform)} ({m.name})");
            }
        }

        // The edited copy of a game mesh, made once. Null if the mesh is not Klara's (other models also have meshes
        // named Skin, Eyes or Hair): the original positions of the changed vertices must match.
        private static Mesh GetEdited(Mesh source, string variant, Part part)
        {
            string key = variant + "|" + source.GetInstanceID();
            if (edited.TryGetValue(key, out Mesh cached))
            {
                return cached;
            }
            Mesh result = null;
            if (source.isReadable)
            {
                Vector3[] pos = source.vertices;
                float worst = 0f;
                for (int i = 0; i < part.Index.Length; i++)
                {
                    worst = Mathf.Max(worst, (pos[part.Index[i]] - part.Original[i]).sqrMagnitude);
                }
                if (worst < 1e-8f)
                {
                    Vector3[] nrm = source.normals;
                    Vector4[] tan = source.tangents;
                    for (int i = 0; i < part.Index.Length; i++)
                    {
                        int k = part.Index[i];
                        pos[k] = part.Position[i];
                        if (nrm.Length == pos.Length) nrm[k] = part.Normal[i];
                        if (tan.Length == pos.Length) tan[k] = part.Tangent[i];
                    }
                    result = UnityEngine.Object.Instantiate(source);
                    result.name = source.name + "_KlaraFace_" + variant;
                    result.vertices = pos;
                    if (nrm.Length == pos.Length) result.normals = nrm;
                    if (tan.Length == pos.Length) result.tangents = tan;
                    result.bounds = source.bounds;
                    result.UploadMeshData(true);
                    Plugin.Log.LogInfo($"Klara face {variant}: edited copy of {source.name} ({part.Index.Length} of {source.vertexCount} vertices changed)");
                }
                else if (Plugin.VerboseLog.Value)
                {
                    Plugin.Log.LogInfo($"Klara face: mesh {source.name} with {source.vertexCount} vertices is not Klara's, skipped");
                }
            }
            else
            {
                Plugin.Log.LogWarning($"Klara face: mesh {source.name} is not readable, left as it is");
            }
            edited[key] = result;
            return result;
        }

        private static string Path(Transform t)
        {
            string p = t.name;
            for (Transform x = t.parent; x != null; x = x.parent)
            {
                p = x.name + "/" + p;
            }
            return p;
        }
    }
}
