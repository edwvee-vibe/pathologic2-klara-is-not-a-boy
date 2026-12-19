using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using UnityEngine;
using UnityEngine.Rendering;

namespace Pathologic2KlaraIsNotABoy
{
    // Klara's hair under the cap (like in Pathologic 2005): haircuts modelled for her in Blender (blender/model_hair.py)
    // from the hair strands (textures) of Pathologic 2 characters (Capella, Nata), and Nata's
    // and Martha's own hair fitted to her. In the mesh space of Klara's Skin, skinned to Head_M and a little to NeckPart1_M,
    // recoloured dark auburn.
    // For every Klara Skin renderer the mod adds a sibling SkinnedMeshRenderer "KlaraFaceHair" on the same two bones,
    // with the bind poses of the Skin mesh; each style has its mesh and a copy of her eyelash material
    // (Pathologic/Universal Dithered, as the other NPC hair) with its textures. The hair is drawn only while the edited
    // face is on and follows the Skin renderer's visibility every frame.
    internal static class KlaraHair
    {
        private const string ResourceName = "KlaraHairData.bin.gz";
        private static readonly string[] BoneNames = { "Head_M", "NeckPart1_M" };
        public const string None = "None";

        // A texture as stored in the DLL: DXT5, the whole mip chain, rows from the bottom. Styles that use the same
        // texture share one TexData and so one Texture2D.
        private sealed class TexData
        {
            public int Width, Height, Mips;
            public byte[] Data;
            public Texture2D Texture;
        }

        private sealed class Style
        {
            public string Name;
            public Vector3[] Pos, Nrm;
            public Vector2[] Uv, W;
            public int[] Tris;
            public TexData[] Tex = new TexData[3];
            public Mesh Mesh;         // made by PrepareAssets (no bind poses yet, still readable)
            public bool Finished;     // bind poses set and uploaded, bounds and material made (Finish)
            public Material Material;
            public Bounds Bounds;
        }

        private sealed class Entry
        {
            public SkinnedMeshRenderer Skin, Hair;
            public Style Shown;
        }

        private static readonly List<Style> styles = new List<Style>();
        private static readonly List<Entry> entries = new List<Entry>();
        private static Matrix4x4[] bind;      // bind poses of Head_M / NeckPart1_M in the Skin mesh (same for every Klara)
        private static Material lashes;       // Klara's eyelash material, the base of the hair materials

        public static IEnumerable<string> Names
        {
            get
            {
                foreach (Style s in styles)
                {
                    yield return s.Name;
                }
            }
        }

        public static bool Load()
        {
            try
            {
                using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(ResourceName))
                {
                    if (s == null)
                    {
                        throw new Exception("embedded hair data missing");
                    }
                    using (var gz = new GZipStream(s, CompressionMode.Decompress))
                    using (var r = new BinaryReader(gz))
                    {
                        if (new string(r.ReadChars(4)) != "KHR3")
                        {
                            throw new Exception("embedded hair data has an unknown format");
                        }
                        int count = r.ReadInt32();
                        for (int v = 0; v < count; v++)
                        {
                            var st = new Style { Name = System.Text.Encoding.UTF8.GetString(r.ReadBytes(r.ReadInt32())) };
                            int nv = r.ReadInt32(), nt = r.ReadInt32();
                            st.Pos = new Vector3[nv]; st.Nrm = new Vector3[nv]; st.Uv = new Vector2[nv]; st.W = new Vector2[nv];
                            var f = new float[nv * 10];
                            Buffer.BlockCopy(ReadExactly(r, f.Length * 4), 0, f, 0, f.Length * 4);
                            for (int i = 0, o = 0; i < nv; i++, o += 10)
                            {
                                st.Pos[i] = new Vector3(f[o], f[o + 1], f[o + 2]);
                                st.Nrm[i] = new Vector3(f[o + 3], f[o + 4], f[o + 5]);
                                st.Uv[i] = new Vector2(f[o + 6], f[o + 7]);
                                st.W[i] = new Vector2(f[o + 8], f[o + 9]);
                            }
                            st.Tris = new int[nt * 3];
                            Buffer.BlockCopy(ReadExactly(r, st.Tris.Length * 4), 0, st.Tris, 0, st.Tris.Length * 4);
                            for (int k = 0; k < 3; k++)
                            {
                                int w = r.ReadInt32();
                                if (w == 0) // the same texture as the previous style's (stored once)
                                {
                                    st.Tex[k] = styles[styles.Count - 1].Tex[k];
                                    continue;
                                }
                                var t = new TexData { Width = w, Height = r.ReadInt32(), Mips = r.ReadInt32() };
                                t.Data = ReadExactly(r, r.ReadInt32());
                                st.Tex[k] = t;
                            }
                            styles.Add(st);
                        }
                    }
                }
                return true;
            }
            catch (Exception e)
            {
                styles.Clear();
                Plugin.Log.LogError("Klara hair data could not be read, no hair: " + e.Message);
                return false;
            }
        }

        private static byte[] ReadExactly(BinaryReader r, int n)
        {
            byte[] b = r.ReadBytes(n);
            if (b.Length != n)
            {
                throw new EndOfStreamException("embedded hair data is truncated");
            }
            return b;
        }

        private static Style Find(string name)
        {
            foreach (Style s in styles)
            {
                if (s.Name == name)
                {
                    return s;
                }
            }
            return null;
        }

        private static Texture2D Tex(TexData d, bool linear, string name)
        {
            if (d.Texture != null)
            {
                return d.Texture;
            }
            // Past the texture's edge it must not repeat (at the far mip levels the tips of the strands, which end at
            // the bottom edge, picked up the dark roots at the top of the texture).
            var t = new Texture2D(d.Width, d.Height, TextureFormat.DXT5, d.Mips, linear)
            {
                name = name, wrapMode = TextureWrapMode.Clamp, anisoLevel = 4
            };
            t.LoadRawTextureData(d.Data);
            t.Apply(false, true); // uploaded to the GPU, CPU copy freed
            d.Texture = t;
            d.Data = null;
            return t;
        }

        // The expensive part of a style, independent of the game's models: the textures (DXT5, ~1 ms) and the mesh
        // without bind poses. Done when the plugin starts for the style chosen in the config, so the first frame with
        // Klara does not pay for it; other styles the first time they are chosen.
        public static void PrepareAssets(string name)
        {
            Style st = Find(name);
            if (st == null)
            {
                return;
            }
            try
            {
                PrepareAssets(st);
            }
            catch (Exception e)
            {
                Plugin.Log.LogError($"Klara hair {st.Name} failed: {e}");
                styles.Remove(st);
            }
        }

        private static void PrepareAssets(Style st)
        {
            if (st.Mesh != null)
            {
                return;
            }
            var sw = System.Diagnostics.Stopwatch.StartNew();
            var m = new Mesh { name = "KlaraFaceHair_" + st.Name };
            m.vertices = st.Pos;
            m.normals = st.Nrm;
            m.uv = st.Uv;
            var bw = new BoneWeight[st.Pos.Length];
            for (int i = 0; i < bw.Length; i++)
            {
                bw[i] = new BoneWeight { boneIndex0 = 0, weight0 = st.W[i].x, boneIndex1 = 1, weight1 = st.W[i].y };
            }
            m.boneWeights = bw;
            m.triangles = st.Tris;
            m.RecalculateTangents();
            m.RecalculateBounds();
            st.Mesh = m;
            Tex(st.Tex[0], false, st.Name + "_MainTex");
            Tex(st.Tex[1], true, st.Name + "_BumpMap");
            Tex(st.Tex[2], false, st.Name + "_SpecGlossMap");
            st.W = st.Uv = null;
            st.Nrm = null;
            st.Tris = null;
            Plugin.Log.LogInfo($"Klara hair {st.Name}: mesh and textures ready in {sw.Elapsed.TotalMilliseconds:F1} ms");
        }

        // The rest, once Klara's model is known: bind poses (then the mesh goes to the GPU only), bounds, material.
        private static void Finish(Style st)
        {
            PrepareAssets(st);
            if (st.Finished)
            {
                return;
            }
            st.Mesh.bindposes = bind;
            st.Mesh.UploadMeshData(true);
            // local bounds around the head bone: the hair in that bone's space, with room for the neck part
            var b = new Bounds(bind[0].MultiplyPoint3x4(st.Pos[0]), Vector3.zero);
            foreach (Vector3 p in st.Pos)
            {
                b.Encapsulate(bind[0].MultiplyPoint3x4(p));
            }
            b.Expand(0.1f);
            st.Bounds = b;
            st.Pos = null;

            Material mat;
            if (lashes != null)
            {
                mat = new Material(lashes);
            }
            else
            {
                Shader sh = Shader.Find("Pathologic/Universal Dithered");
                if (sh == null)
                {
                    throw new Exception("no eyelash material and no Pathologic/Universal Dithered shader");
                }
                mat = new Material(sh);
            }
            mat.name = "KlaraFaceHair_" + st.Name;
            mat.SetTexture("_MainTex", st.Tex[0].Texture);
            mat.SetTexture("_BumpMap", st.Tex[1].Texture);
            mat.SetTexture("_SpecGlossMap", st.Tex[2].Texture);
            mat.SetColor("_Color", Color.white);
            mat.SetFloat("_GlossMapScale", 1f);
            mat.SetFloat("_Cutoff", 0.5f);
            st.Material = mat;
            st.Finished = true;
            Plugin.Log.LogInfo($"Klara hair {st.Name}: {st.Mesh.vertexCount} vertices, material from {(lashes != null ? lashes.name : "shader")}, shader {mat.shader.name}");
        }

        // Called for every new Klara Skin renderer (original game mesh passed for its bind poses).
        public static void Attach(SkinnedMeshRenderer skin, Mesh skinMesh)
        {
            if (styles.Count == 0)
            {
                return;
            }
            try
            {
                Transform[] bones = skin.bones;
                Matrix4x4[] skinBind = skinMesh.bindposes;
                var use = new Transform[2];
                var b = new Matrix4x4[2];
                for (int k = 0; k < 2; k++)
                {
                    int idx = Array.FindIndex(bones, x => x != null && x.name == BoneNames[k]);
                    if (idx < 0 || idx >= skinBind.Length)
                    {
                        if (k == 0)
                        {
                            Plugin.Log.LogWarning("Klara hair: bone Head_M not found, no hair on " + skin.name);
                            return;
                        }
                        use[1] = use[0]; b[1] = b[0]; // no neck bone: everything on the head
                        continue;
                    }
                    use[k] = bones[idx];
                    b[k] = skinBind[idx];
                }
                if (bind == null)
                {
                    bind = b;
                }
                if (lashes == null)
                {
                    foreach (SkinnedMeshRenderer r in skin.transform.parent.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    {
                        if (r.sharedMesh != null && r.sharedMesh.name.StartsWith("Hair") && r.sharedMaterial != null)
                        {
                            lashes = r.sharedMaterial;
                            break;
                        }
                    }
                }

                var go = new GameObject("KlaraFaceHair");
                go.layer = skin.gameObject.layer;
                go.transform.SetParent(skin.transform.parent, false);
                go.transform.localPosition = skin.transform.localPosition;
                go.transform.localRotation = skin.transform.localRotation;
                go.transform.localScale = skin.transform.localScale;
                var hair = go.AddComponent<SkinnedMeshRenderer>();
                hair.bones = use;
                hair.rootBone = use[0];
                hair.shadowCastingMode = ShadowCastingMode.On;
                hair.receiveShadows = true;
                hair.lightProbeUsage = skin.lightProbeUsage;
                hair.reflectionProbeUsage = skin.reflectionProbeUsage;
                hair.probeAnchor = skin.probeAnchor;
                hair.quality = skin.quality;
                hair.enabled = false;
                entries.Add(new Entry { Skin = skin, Hair = hair });
                Sync();
                if (Plugin.VerboseLog.Value)
                {
                    Plugin.Log.LogInfo("Klara hair added to " + skin.transform.parent?.name);
                }
            }
            catch (Exception e)
            {
                Plugin.Log.LogError("Klara hair failed: " + e);
            }
        }

        // Every frame: the chosen style, shown only with the edited face and while the Skin renderer is drawn.
        public static void Sync()
        {
            if (entries.Count == 0)
            {
                return;
            }
            Style want = Plugin.Face.Value != "Original" ? Find(Plugin.HairStyle.Value) : null;
            if (want != null)
            {
                try
                {
                    Finish(want);
                }
                catch (Exception e)
                {
                    Plugin.Log.LogError($"Klara hair {want.Name} failed: {e}");
                    styles.Remove(want);
                    want = null;
                }
            }
            for (int i = entries.Count - 1; i >= 0; i--)
            {
                Entry e = entries[i];
                if (e.Skin == null || e.Hair == null)
                {
                    if (e.Hair != null)
                    {
                        UnityEngine.Object.Destroy(e.Hair.gameObject);
                    }
                    entries.RemoveAt(i);
                    continue;
                }
                if (want != null && e.Shown != want)
                {
                    e.Hair.sharedMesh = want.Mesh;
                    e.Hair.sharedMaterial = want.Material;
                    e.Hair.localBounds = want.Bounds;
                    e.Shown = want;
                }
                bool show = want != null && e.Skin.enabled && e.Skin.gameObject.activeInHierarchy;
                if (e.Hair.enabled != show)
                {
                    e.Hair.enabled = show;
                }
            }
        }
    }
}
