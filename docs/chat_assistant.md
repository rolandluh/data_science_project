# Chat for finding sites

The chat (**Ask** on the map) turns a sentence into the normal inputs of the page and explains the result. Rules read every
message. A small language model that we trained ourselves can help with messages the rules do not fully understand.
**All numbers come from the optimizer, never from the chat.**

What a user can do with it: `app/README.md`. Switching the model on for the server: `docs/deployment.md`.

## How a message is read

1. **Rules** (`app/js/understand.js`, in the browser) find the town or Landkreis, radius, charger type, budget and number of
   sites, in English and German. Small typing mistakes are corrected ("stutgart"). If a name is too different, the chat asks
   "Do you mean ...?".
2. **Unknown words left?** If not, the message is finished and nothing leaves the browser.
3. **Language model** (`src/assistant.py`, on our own server): only then it reads the message and returns settings, for example
   `{"action": "search", "place": "ulm", "charger": "dc", "budget_eur": 400000}`.
4. **Check** (`app/js/assistant.js`): a town must exist and a number must be in the message, everything else is dropped.
5. **Combine:** what the rules found stays, the model fills the gaps. The chat shows these guesses ("I understood: ..."), so
   the user can correct them.
6. **Conversation** (`app/js/conversation.js`) asks for a missing area, radius, charger type or budget. Then the optimizer
   calculates.

If the model is off, busy or slower than 8 seconds, the chat uses the rules alone.

## Why both

| | Rules | Language model |
|---|---|---|
| Good at | clear words, numbers, names, typing mistakes | meaning ("something speedy", "400 grand"), questions that are not about sites |
| Weak at | wordings nobody wrote down | can invent numbers, needs about 1 second and 1.7 GB of memory |

Free answers of the model were tried and not used: it contradicted the page on AC or DC at supermarkets and does not know our
data.

## The model

- **Base:** Qwen2.5-1.5B-Instruct (Apache 2.0), trained with QLoRA in `ai/train_assistant.ipynb` on bwJupyter.
- **Data:** 3,000 generated training questions, 300 for validation, 200 for the test (other sentence parts and towns), and 38
  written by hand.
- **Compressed** to about 5 bits per number (Q4_K_M), 986 MB, run by llama.cpp without a graphics card.

| Fully correct answers | 200 generated questions | 38 written by hand |
|---|---|---|
| Base model without training | 22.5 % | 47 % |
| After the training | 96.5 % | 97 % |
| After the compression | 86.5 % | 97 % |

The compressed model often made up a budget. Step 4 removes a number that is not in the message.

## Validation

An answer counts only if area, radius, charger type, budget and number of sites are all right.

| Messages | Use | Rules | Rules and model |
|---|---|---|---|
| 60 (`ai/messages_seen.mjs`) | seen while building | 70 % | 88 % |
| **40** (`ai/messages_final.mjs`) | **final test, used once** | **68 %** | **85 %** |
| 90 (`ai/messages_ai_written.mjs`) | second test, first run | 81 % | 91 % |

On the 40 messages the model corrected 7 and made none worse; on the 90 it corrected 10 and made 1 worse (exact McNemar test:
p = 0.016 and p = 0.012). The 90 messages showed two wrong budgets that were fixed afterwards, so they no longer count as
unseen. One wrong expected answer among them was corrected before counting.

Again: `node ai/compare_chat.mjs` (60 and 40 messages; page server and model must run). Tests: `tests/test_chat.py`,
`tests/test_assistant.py`.

## Limits

- **All test messages were written by an AI assistant that also worked on the rules, none by real visitors.** The numbers show
  that the model helps on these messages, not how well the chat works in real use.
- Hints are not understood ("people should be done in 20 minutes"), nor long German number words ("sechshunderttausend"). The
  chat then asks for the missing value.
- The model was trained on single questions, not on conversations.
- Speed: 0.9 seconds per message (median) on a laptop with 2 processor threads. Not measured on the server.

## Run it on a team computer

The model and the program are not in Git (too large). Without them the chat works with its rules.

1. Put the llama.cpp program in `ev-assistant-local/llama/` and the model (`.gguf`) in `ev-assistant-local/model/`, both in
   your home folder. The training notebook saves the model on bwJupyter.
2. `python src/assistant.py`, and in a second window `python src/serve.py`.
3. Open http://localhost:8000/app/ and try "400 grand for something speedy near ulm please".
