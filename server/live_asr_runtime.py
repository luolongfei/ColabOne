"""SenseVoice inference in the remote model environment, outside the controller."""
from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from .live_visual_runtime import ColabOneResidentModelWorker, _read_packet, _write_packet, _colabone_worker_protocol_output
else:
    from live_visual_runtime import ColabOneResidentModelWorker, _read_packet, _write_packet, _colabone_worker_protocol_output


class ColabOneResidentAsrWorker(ColabOneResidentModelWorker):
    def transcribe(self, pcm: bytes, language: str) -> str:
        self.start()
        header, payload = self.request({"type": "transcribe", "language": language}, pcm)
        if header.get("type") != "transcript" or payload:
            self.close()
            raise RuntimeError("语音识别进程返回无效响应")
        return str(header.get("text") or "")


def colabone_asr_worker_main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args()
    import os
    os.environ["MPLBACKEND"] = "Agg"
    output = _colabone_worker_protocol_output()
    try:
        import numpy as np
        from funasr import AutoModel
        model = AutoModel(model=str(Path(args.model_dir).resolve(strict=True)),
                          device=args.device, disable_update=True)
        _write_packet(output, {"type": "ready", "model_loaded": True})
        while True:
            header, pcm = _read_packet(sys.stdin.buffer)
            if header.get("type") != "transcribe" or len(pcm) % 2 or len(pcm) > 16000 * 2 * 180:
                raise ValueError("invalid ASR request")
            waveform = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
            result = model.generate(input=waveform, cache={}, language=header.get("language", "auto"), use_itn=True)
            if isinstance(result, list):
                result = result[0] if result else {}
            text = str(result.get("text", "")) if isinstance(result, dict) else str(result)
            _write_packet(output, {"type": "transcript", "text": text})
    except EOFError:
        pass
    except BaseException as exc:
        import traceback
        traceback.print_exc(file=sys.stderr)
        _write_packet(output, {"type": "error", "detail": f"{type(exc).__name__}: {exc}"[:2000]})
        raise SystemExit(1)


if __name__ == "__main__":
    colabone_asr_worker_main()
