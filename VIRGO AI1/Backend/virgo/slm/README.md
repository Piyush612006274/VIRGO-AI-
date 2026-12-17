# Virgo SLM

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
