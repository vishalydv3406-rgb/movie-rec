// Optional inference worker. Load no model or runtime during ordinary browsing.
// SRI hashes from the @huggingface/transformers 3.8.1 npm distribution.
const base =
  "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1/dist/";
async function resource(file, hash) {
  const response = await fetch(base + file, {
    integrity: "sha256-" + hash,
    cache: "force-cache",
  });
  if (!response.ok) throw Error(file);
  return URL.createObjectURL(await response.blob());
}
let generator;
async function load() {
  const [script, mjs, wasm] = await Promise.all([
    resource(
      "transformers.min.js",
      "qlACtw54l5jaJj9fmcYr0+j80MEZJYpJPEDBgGSDZfo=",
    ),
    resource(
      "ort-wasm-simd-threaded.jsep.mjs",
      "CPuG7EM8eL+wMsXYSmi46OWo2BJo+jniQxQXmldnpbk=",
    ),
    resource(
      "ort-wasm-simd-threaded.jsep.wasm",
      "xGZV6KlK/EUzjUyyuEBHX4jlAS1SRQmRblBQecAL+jk=",
    ),
  ]);
  const { env, pipeline } = await import(script);
  env.allowLocalModels = false;
  env.backends.onnx.wasm.numThreads = 1;
  env.backends.onnx.wasm.wasmPaths = { mjs, wasm };
  return pipeline("text-generation", "HuggingFaceTB/SmolLM2-360M-Instruct", {
    revision: "a10cc1512eabd3dde888204e902eca88bddb4951",
    dtype: "q8",
    device: "wasm",
    progress_callback: (p) => {
      if (p.status === "progress" && p.file.endsWith(".onnx"))
        postMessage({ progress: Math.round(p.loaded / 1000000) });
    },
  });
}
onmessage = async ({ data }) => {
  try {
    generator ??= await load();
    postMessage({ writing: true });
    const result = await generator(
      [
        {
          role: "system",
          content:
            "You write brief, spoiler-free movie suggestions. Give one concise sentence in English. Use only the supplied movie information. Do not invent plot details.",
        },
        {
          role: "user",
          content:
            "Viewer request: " +
            data.query +
            "\nThe recommended film is " +
            data.film +
            ". Explain why this film fits.",
        },
      ],
      { max_new_tokens: 52, do_sample: false, return_full_text: false },
    );
    const generated = result[0].generated_text;
    const text = Array.isArray(generated)
      ? generated.at(-1)?.content
      : generated;
    if (typeof text !== "string" || !text.trim()) throw Error("empty response");
    postMessage({ answer: text.trim() });
  } catch (err) {
    console.warn(
      "On-device model unavailable",
      err.name,
      err.message.slice(0, 135),
    );
    postMessage({ failed: true });
  }
};
