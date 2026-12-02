"""Local Unsloth 4-bit QLoRA trainer tuned for 6 GB RTX 4050 + 16 GB RAM."""

from __future__ import annotations

import argparse
from pathlib import Path

MODEL_MAP = {
    "1.5b": "unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit",
    "3b": "unsloth/Qwen2.5-3B-Instruct-bnb-4bit",
}

TRAIN_DIR = Path(__file__).resolve().parent
DEFAULT_DATASET = TRAIN_DIR / "data" / "sara_train.jsonl"
DEFAULT_OUT = TRAIN_DIR / "outputs" / "sara-qlora"


def check_vram_preflight() -> None:
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU not detected by PyTorch. Install CUDA PyTorch via training/setup_train_env.ps1.")
    free_bytes, total_bytes = torch.cuda.mem_get_info(0)
    free_gb = free_bytes / (1024**3)
    total_gb = total_bytes / (1024**3)
    print(f"GPU: {torch.cuda.get_device_name(0)} | Free VRAM: {free_gb:.2f} GB / {total_gb:.2f} GB")
    if free_gb < 3.0:
        print(
            "WARNING: Free VRAM is under 3.0 GB. Close Ollama / heavy browser tabs before training to avoid OOM."
        )


def write_modelfile(gguf_path: Path, out_dir: Path) -> Path:
    modelfile = out_dir / "Modelfile"
    modelfile.write_text(
        f'FROM "{gguf_path}"\n'
        "PARAMETER temperature 0.25\n"
        "PARAMETER num_ctx 4096\n"
        'SYSTEM "You are SARA AGENT, a sharp, local-first personal AI assistant for tasks, reminders, and projects."\n',
        encoding="utf-8",
    )
    return modelfile


def train(args: argparse.Namespace) -> None:
    check_vram_preflight()
    if not args.dataset.exists():
        raise FileNotFoundError(f"Dataset not found at {args.dataset}. Run prepare_sara_dataset.py first.")

    # unsloth MUST be imported before transformers/trl so its patches apply first.
    from unsloth import FastLanguageModel, is_bfloat16_supported

    import torch
    from datasets import load_dataset
    from trl import SFTConfig, SFTTrainer

    model_id = MODEL_MAP[args.model]
    print(f"Loading 4-bit base model: {model_id} (max_seq_length={args.max_seq_length}) ...")
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=model_id,
        max_seq_length=args.max_seq_length,
        dtype=None,
        load_in_4bit=True,
    )

    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        lora_alpha=16,
        lora_dropout=0,
        bias="none",
        use_gradient_checkpointing="unsloth",
        random_state=42,
    )

    raw_ds = load_dataset("json", data_files=str(args.dataset), split="train")

    def format_chat(batch: dict) -> dict:
        texts = [
            tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=False)
            for msgs in batch["messages"]
        ]
        return {"text": texts}

    formatted_ds = raw_ds.map(format_chat, batched=True, remove_columns=raw_ds.column_names)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=formatted_ds,
        args=SFTConfig(
            dataset_text_field="text",
            max_length=args.max_seq_length,
            dataset_num_proc=1,
            packing=False,
            per_device_train_batch_size=1,
            gradient_accumulation_steps=8,
            warmup_steps=5,
            max_steps=args.max_steps,
            learning_rate=2e-4,
            fp16=not is_bfloat16_supported(),
            bf16=is_bfloat16_supported(),
            logging_steps=5,
            optim="adamw_8bit",
            weight_decay=0.01,
            lr_scheduler_type="linear",
            seed=42,
            output_dir=str(args.output_dir),
            report_to="none",
        ),
    )

    print("Starting 6GB-safe QLoRA training (batch_size=1, grad_accum=8) ...")
    trainer.train()

    lora_dir = args.output_dir / "lora_adapter"
    model.save_pretrained(str(lora_dir))
    tokenizer.save_pretrained(str(lora_dir))
    print(f"Saved LoRA adapter to {lora_dir}")

    if args.export_gguf:
        gguf_dir = args.output_dir / "gguf"
        print("Exporting Q4_K_M GGUF for Ollama ...")
        model.save_pretrained_gguf(str(gguf_dir), tokenizer, quantization_method="q4_k_m")
        gguf_files = list(gguf_dir.glob("*.gguf"))
        if gguf_files:
            mf = write_modelfile(gguf_files[0], gguf_dir)
            print(f"Ready for Ollama! Run:\n  ollama create sara-custom -f \"{mf}\"")


def main() -> None:
    parser = argparse.ArgumentParser(description="Train SARA AGENT locally on 6GB RTX 4050 with Unsloth QLoRA")
    parser.add_argument("--model", choices=["1.5b", "3b"], default="1.5b", help="Base Qwen2.5 size (1.5b safest, 3b stronger)")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--max-seq-length", type=int, default=1024)
    parser.add_argument("--max-steps", type=int, default=60)
    parser.add_argument("--export-gguf", action="store_true", help="Export Q4_K_M GGUF + Ollama Modelfile after training")
    args = parser.parse_args()
    train(args)


if __name__ == "__main__":
    main()
