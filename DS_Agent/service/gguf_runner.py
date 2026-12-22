import subprocess
import json
import time

MODEL_PATH = "models/mistral.gguf"
LLAMA_BIN = "./llama.cpp/main"

def run_model(prompt, max_tokens=512, temperature=0.2):
    start = time.time()

    result = subprocess.run(
        [
            LLAMA_BIN,
            "-m", MODEL_PATH,
            "-p", prompt,
            "--temp", str(temperature),
            "--n-predict", str(max_tokens)
        ],
        capture_output=True,
        text=True
    )

    return {
        "output": result.stdout.strip(),
        "model": MODEL_PATH,
        "latency": round(time.time() - start, 2),
        "created_at": int(time.time())
    }


