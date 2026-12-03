# Local Offline Models (`models/`)

Large model weight files (`*.onnx`, `*.safetensors`, `*.bin`, `*.pt`) are git-ignored.

## Directory Layout

- `models/embedder/multilingual-e5-small/`
  - Place `intfloat/multilingual-e5-small` here.
  - Preferred ONNX runtime files: `model.onnx` (or `onnx/model.onnx` / `model_quint8_avx2.onnx`), `tokenizer.json`, `config.json`, `special_tokens_map.json`, `tokenizer_config.json`.
- `models/ocr/`
  - RapidOCR (`rapidocr` + `onnxruntime`) PaddleOCR ONNX detection/recognition models.
