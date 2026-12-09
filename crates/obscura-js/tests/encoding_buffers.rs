use obscura_js::runtime::ObscuraJsRuntime;
use serde_json::json;

#[test]
fn utf8_encoding_respects_scalar_and_buffer_boundaries() {
    let mut runtime = ObscuraJsRuntime::new();
    let result = runtime.evaluate(r#"(() => {
        const encoder = new TextEncoder();
        const text = "A😀\uD800";
        const output = new Uint8Array(8).fill(99);
        const short = encoder.encodeInto(text, output.subarray(1, 4));
        const full = encoder.encodeInto(text.slice(1), output.subarray(1));
        return [Array.from(encoder.encode()), Array.from(encoder.encode(text)),
                [short.read, short.written], [full.read, full.written], Array.from(output)];
    })()"#).unwrap();
    assert_eq!(result, json!([[], [65,240,159,152,128,239,191,189], [1,1], [3,7],
        [99,240,159,152,128,239,191,189]]));
}

#[test]
fn search_params_decode_as_scalar_values_and_preserve_bom() {
    let mut runtime = ObscuraJsRuntime::new();
    let result = runtime.evaluate(r#"(() => {
        const params = new URLSearchParams("a=😀+b&b=%EF%BB%BFwhole&c=😀%GG%41%FF");
        return [params.get('a'), params.get('b'), params.get('c')];
    })()"#).unwrap();
    assert_eq!(result, json!(["😀 b", "\u{feff}whole", "😀%GGA�"]));
}
