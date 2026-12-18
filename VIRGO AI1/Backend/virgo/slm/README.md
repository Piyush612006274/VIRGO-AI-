# Virgo SLM

## Virgo Native

Start the desktop with `./Launch-VIRGO.ps1`. Choose **Training** in the
sidebar or send `/training` in chat. The header shows **Virgo Native**.
The default is local even when a cloud API key exists. A missing or damaged
checkpoint leaves the trainer available. PyTorch and safetensors are required.

| Command | Effect |
| --- | --- |
| `/train` or `Virgo apna SLM train karo` | Start a local training run |
| `/train status` | See the current run and model scores |
| `/train pause`, `/train resume`, `/train cancel` | Control the current run |
| `/correct A cow says moo.` | Review the last question and replacement answer |
| `/teach What sound does a cow make? => A cow says moo.` | Review a new teaching pair |
| `/train auto on`, `/train auto off` | Enable or disable training after approval for this session |
| `/rollback` | Review and restore the last verified checkpoint |
| `/build <issue>` | Open the self-build review workflow with the issue filled in |

The correction editor requires **Approve correction**. Virgo keeps approved
pairs in `Database/learning/native_feedback.sqlite3` on this device. Do not
include secrets or personal information. Only approved replacements join
training. Mistaken answers, chat history and audio stay out. Removing a pair
excludes it from future runs. Older checkpoints retain their learned weights.

The self-build workflow is separate. Inspect the proposed target and plan,
prepare a candidate, review test results and the diff, then accept or reject
it. The command leaves automatic installation off. The small model may be
unable to write a working change. A failed proposal never counts as a fix.

### Training and evaluation

Run `./Train-VIRGO.ps1` from the repository root for the CLI workflow.
It uses the project's CUDA interpreter if present. Use `-Cpu` to force CPU.
A fresh run starts with a new vocabulary and random weights. Continuing
training uses a local Virgo checkpoint without personal corrections and
replays the current approved examples. The training loop gives extra practice
to examples it mispredicts. Each new checkpoint must pass the definition,
general content, addition, list length, privacy, language, safety and
correction checks before the active version changes. A cross-process lock
prevents concurrent writes. An interrupted run leaves the old version active.

The native network uses positional embeddings, attention pooling, two GRU
decoder layers and a separate neural digit-and-carry classifier. Its 4,120
built-in questions include templated variations. It covers English, Hinglish
and Devanagari prompts. Hindi replies are in Roman script. Revision 2 loads
only weights and vocabulary for inference. Desktop actions, identity checks
and calculators run outside the benchmark. Uncertain responses can still be
wrong. The chat may request more context.

From `VIRGO AI1/Backend` run `python -m virgo.slm.validate_native`.
The active ID is in `Database/models/virgo-native/active.txt`. Open
`versions/<id>/decoder-validation.json` there for every CPU prediction.
The 270 definition prompts map to token sequences learned during training.
The 39 general prompts use a separate content rubric and report literal
matches separately. Their topics were used to develop lessons and their
scores guide checkpoint selection. They measure regression performance on
familiar material. For a separate evaluation keep additional questions
outside the training and selection loop. No pretrained language model,
retrieval, calculator, quick replies or learned addition head are used in
either decoder evaluation.

## Legacy model

Only an explicit `VIRGO_LLM_MODE=legacy` setting enables the older provider
selection described below. Leave it unset for independent Virgo training and chat.

`provider.py` connects the local model to Virgo's conversation interface.
`runtime.py` loads the model and generates text locally. Model weights and the
manifest are stored separately in `VIRGO AI1/Database/models/virgo-slm`.
`conversation_dataset.py`, `conversation_training.py`, and
`conversation_evaluation.py` manage conversation training and evaluation.
`self_build_sft.py` contains adapter training, and `model_assets.py` prepares
the local SLM and shared action embedder assets. The rest of Virgo's UI and
shared learning services call these modules and remain in their own folders.
The installed manifest identifies the base as SmolLM2-135M-Instruct and says
it was not trained by Virgo. Existing provider imports remain compatible.

## Voice and companion mode

Virgo Native uses the Standard voice pipeline. **Local speech language**
controls Whisper for Standard speech and dictation. Leave it on Auto detect
for mixed input, or select Hindi / Hinglish or English when detection struggles.
The optional `VIRGO_STT_LANGUAGE` setting accepts `auto`, `hi` or `en` at startup.
Windows speech prefers Microsoft Heera when installed. Gemini Live uses its
own recognition and Aoede voice.

Whisper and Windows voice synthesis remain separate from text training.

To teach an app routine, say “Study mode chalao”, then “Haan”, then
“Brave aur Calculator kholo”. Virgo checks local installation before saving
the routine in the device's learning directory. Say “Run study mode” to
request the launches. Consent is limited to the next turn of the same
conversation and expires after three minutes. Learning does not launch apps
or install new software.

## Legacy adapter training

Run from `VIRGO AI1/Backend` with the local training dependencies installed.
Close any other Virgo training session first.

```powershell
python -m virgo.slm.companion --data ../Database --epochs 3 --lr 0.001
```

This command trains a LoRA adapter using only the hand-authored pack in
`companion.py`. It starts from the installed conversation adapter if present.
It does not modify review decisions, collect chat history or read microphone
recordings. Regular desktop training still requires reviewed examples.
The short examples use gradient checkpointing and a separate 1 GiB free RAM
check for the 135M base. Each run writes a versioned report and candidate to
`Database/learning/conversation_adapter/versions`. Activation requires lower
held-out loss and passing the independent language, safety, privacy and
capability checks. A rejected candidate leaves the previous weights in use.
Restart Virgo to load a newly activated adapter.
