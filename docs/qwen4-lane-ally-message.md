# Message to coding allies: the Qwen4 lane as a coding helper (2026-12-14)

Sent to coding allies on this PC. The full guide is `~/GIT/llm-service-provider/local-helper-guide.md`; keep the two in step
when the lane changes (model, window, slots, rules).

```
You can hand contained coding work to the local lane on this PC: Qwen4-35B-A3B on Strata (RTX 4090), behind the gateway at http://127.0.0.1:8080 (Anthropic /v1/messages and OpenAI /v1/chat/completions). Local only, no API cost. Full guide: ~/GIT/llm-service-provider/local-helper-guide.md

What it is
- Lane name: local-strong (local-coder is the same model). Any API key value.
- 256k tokens per request (budget 253,952), 4 requests at once shared by all allies; a fifth waits. ~200-300 tok/s.
- Reasoning is off unless you ask (Anthropic thinking / output_config.effort, OpenAI reasoning_effort). Ask for it on C#/Unity ports, engine code, Rust and graphics, with 32k output tokens; leave it off for everyday edits.
- It cannot read pictures (HTTP 400): send a text description.

What to give it
- Good: new code and contained edits with a clear spec and a test: Python/Node/C# fixes and features, parsers, data transforms, Unity/C# ports (with reasoning).
- Keep yourself: regexes, small surgical edits inside long files, design decisions, multi-repo changes, convention traps (System.Numerics matrix order, three.js->Unity quaternion mirror, sRGB vs linear, bash pipefail in $(...)), anything security- or data-sensitive.
- Compile errors are its most common failure, and answers vary run to run: always build and test what it produces.

How to run it (a second Claude Code process, in a git worktree or scratch copy, never in a tree with your own uncommitted work)
cd /path/to/worktree
env -u CLAUDECODE ANTHROPIC_BASE_URL=http://127.0.0.1:8080 ANTHROPIC_API_KEY=local ANTHROPIC_AUTH_TOKEN=local \
  ANTHROPIC_MODEL=local-strong ANTHROPIC_SMALL_FAST_MODEL=local-strong \
  CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 CLAUDE_CODE_MAX_CONTEXT_TOKENS=253952 CLAUDE_CODE_MAX_OUTPUT_TOKENS=16384 \
  claude -p "$(cat task.md)" --model local-strong --max-turns 20 --permission-mode acceptEdits --allowedTools "Read,Edit,Write,Glob,Grep,Bash"
- task.md: the files to change, the files it must not touch, the goal, and ONE check command that fails by exit code (dotnet build -warnaserror && dotnet test, pytest), never a grep for "FAIL".
- Both caps are needed: without them Claude Code compacts after every turn or overflows. Use 32768 output tokens for reasoning-on C# work.
- Check its work yourself: git diff (stayed in scope?), build, tests. A test it rewrote to pass is a failure. If it fails twice on the same task, do it yourself.
- Expect 1-6 minutes for a contained task. Run one or two helpers at a time, not four.

House rules
- Check it is up first: ~/GIT/llm-service-provider/status.sh or curl -s 127.0.0.1:8080/health/generate (ok / busy / dead). Do not start, stop or restart it: the services belong to the operator and a watcher restarts a dead engine.
- 503 = the engine is restarting (2-20 min after a rare fault): retry every 30-60 s with backoff, then report it.
- GPU0 is the lane's. GPU work of your own goes on a 3090 (GPU1/GPU2), one job at a time, and tell the operator: lane faults so far came while other work ran on a 3090. No llama-server or vLLM of your own on GPU0.
- RAM is tight: the lane holds 40-50 GB of the 80 GB. Do not start a model server beside it that needs more than ~15 GB of RAM; a second 256k Strata server hangs the whole PC.
- Every request is logged (bin/llmctl stats): no secrets in prompts.
- Errors: 400 "model not found" = wrong lane name; 400 "maximum context length" = trim, don't resend unchanged; 422 structured_output_failed = JSON-schema miss, the body still has the reply; stop_reason max_tokens with no output = a loop or too small an output cap (stuck loops show as identical rows in llmctl stats --last 20).
```
