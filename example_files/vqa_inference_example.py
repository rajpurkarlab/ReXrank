"""ReXrank VQA example: MedGemma-4B-it on the ReXrank VQA input format.

    python vqa_inference_example.py --input_json_file <input_json_file> \
        --save_json_file <output_json_file> --img_root_dir <img_root_dir>

Input  (see explore/vqa_submission_guideline.html):
    {question_id: {"study_id": str, "image_path": [str, ...], "question": str,
                   "options": ["A. ...", "B. ...", "C. ...", "D. ..."], "context": str}}
Output: the same JSON with "model_prediction" (the model's answer text) added to every entry.

The prompt is the one used for MedGemma-4B-it on the ReXrank VQA leaderboard. This model uses only the first image;
your model may use all of them. The script saves after every question and resumes from an existing output file.
"""
import argparse
import json
import os

import torch
from PIL import Image
from transformers import AutoModelForImageTextToText, AutoProcessor

SYSTEM_PROMPT = ("You are a medical expert assistant. Your task is to answer multiple-choice questions about medical "
                 "images. Please analyze the image carefully and select the single most correct answer. "
                 "Reply with only the letter of your choice (A/B/C/D).")


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input_json_file", required=True)
    parser.add_argument("--save_json_file", required=True)
    parser.add_argument("--img_root_dir", required=True)
    parser.add_argument("--model_path", default="google/medgemma-4b-it")
    return parser.parse_args()


def build_prompt(question, options, context=""):
    parts = ["Question: " + question.strip()]
    if context and context.strip():
        parts.append("\nContext: " + context.strip())
    parts += ["\nOptions:", "\n".join(options), "\nAnswer:"]
    return "\n".join(parts)


def main():
    args = parse_args()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = AutoModelForImageTextToText.from_pretrained(args.model_path, torch_dtype=torch.bfloat16,
                                                        device_map=device)
    processor = AutoProcessor.from_pretrained(args.model_path)
    model.eval()

    with open(args.input_json_file) as f:
        cases = json.load(f)
    results = {}
    if os.path.exists(args.save_json_file):
        with open(args.save_json_file) as f:
            results = json.load(f)

    for i, (question_id, case) in enumerate(cases.items(), 1):
        if question_id in results and "model_prediction" in results[question_id]:
            continue
        entry = dict(case)
        try:
            image = Image.open(os.path.join(args.img_root_dir, case["image_path"][0])).convert("RGB")
            messages = [
                {"role": "system", "content": [{"type": "text", "text": SYSTEM_PROMPT}]},
                {"role": "user", "content": [
                    {"type": "text", "text": build_prompt(case["question"], case["options"], case.get("context", ""))},
                    {"type": "image", "image": image}]},
            ]
            inputs = processor.apply_chat_template(messages, add_generation_prompt=True, tokenize=True,
                                                   return_dict=True, return_tensors="pt").to(device, dtype=torch.bfloat16)
            input_len = inputs["input_ids"].shape[-1]
            with torch.inference_mode():
                output = model.generate(**inputs, max_new_tokens=16, do_sample=False)
            entry["model_prediction"] = processor.decode(output[0][input_len:], skip_special_tokens=True).strip()
        except Exception as e:  # an unanswered question is scored as wrong
            print(f"{question_id}: {e}")
            entry["model_prediction"] = ""
        results[question_id] = entry
        with open(args.save_json_file, "w") as f:
            json.dump(results, f, indent=2)
        print(f"[{i}/{len(cases)}] {question_id}: {entry['model_prediction']!r}")


if __name__ == "__main__":
    main()
