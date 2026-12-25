# pushary-crewai

Phone approvals for CrewAI agents. Your agent asks, your user taps Approve or Deny.

[Full walkthrough: Human-in-the-loop for CrewAI](https://pushary.com/human-in-the-loop-crewai?utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=readme)

[![CI](https://github.com/Pushary/pushary-crewai/actions/workflows/ci.yml/badge.svg)](https://github.com/Pushary/pushary-crewai/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pushary-crewai)](https://pypi.org/project/pushary-crewai/)
[![license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

## What you need

- A Pushary Partner plan, from $99 a month. [Start the trial](https://pushary.com/sign-up?from=agent&plan=partner&utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=partner-start).
- An API key from [Partner onboarding](https://pushary.com/onboarding/partner?utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=partner-start), set as `PUSHARY_API_KEY`.
- Your users install the free Pushary app ([iPhone](https://apps.apple.com/us/app/pushary/id6785677563), [Android](https://play.google.com/store/apps/details?id=com.pushary.app)). They never sign up or pay.
- No phone at hand? Test with a [sandbox key](https://pushary.com/docs/agents/embed-testing?utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=guide#api-sandbox) in place of the live one. Any plan or trial can make one. A simulator answers right away, with yes or the first option, and nobody gets a notification. Leave out the `connect` call: a sandbox key can't connect a customer.

## What your customer gets

1. They open your connect link once. It shows your product's name and logo and connects their phone.
2. When your crew calls the ask tool, a push notification titled with your product name arrives, such as **Acme needs your approval**.
3. They approve or decline, pick an option or type an answer. A decline, an expired question or no answer tells the agent not to proceed.

**Miss the push and Pushary calls them.** With a full-access key, turn on calls and confirm your brand name in your Pushary dashboard under **Calls**. A yes-or-no approval your customer leaves unanswered then rings their phone: "Hi Sam, this is Pushary calling for Acme." They answer out loud, and your code gets the answer as if they had tapped it. They opt in first: they turn calls on in the Pushary app and confirm their number on a free test call. A key bound to one customer never places a call. The call rings 2 minutes after the decision opens unless you set another delay. Outside the customer's calling hours (8 to 21 by default) it waits for the next window if the decision is still open then, and past their daily call limit it does not ring. With about 20 seconds of ringing and up to 3 minutes of talk, the decision must stay open, and your code must still take the answer, for at least 6 minutes after it opens. The ask tool waits only 55 seconds, so it never hears the call. Use a saved Flow, as in the [Flow example](examples/flow_feedback.py), which reads a spoken answer the same way as a tapped one. Partner Launch, Growth and Scale include 30, 300 and 1,000 call minutes a month, metered past that up to a monthly spend cap you set. Calls start once your Partner plan is paid. [How calls work](https://github.com/Pushary/pushary-python#ring-the-end-user-when-nobody-answers)

Pushary hosts the phone delivery, the decision record and the [audit log](https://pushary.com/docs/agents/audit-log?utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=readme). CrewAI keeps the crew and any saved Flow. Your app keeps its own sign-in, the customer ID and the action itself.

## Quick start

```bash
pip install pushary-crewai
export PUSHARY_API_KEY=pk_xxx.xxx
```

```python
from crewai import Agent, Task, Crew
from pushary_crewai import connect, make_ask_human_tool

link = connect("user_123")  # once per user: show them this link

agent = Agent(
    role="Ops",
    goal="Ship safely",
    backstory="Careful operator.",
    tools=[make_ask_human_tool("user_123")],
)
task = Task(
    description="Draft the release. Before finalizing, call ask_human to get approval.",
    expected_output="approved release notes",
    agent=agent,
)
Crew(agents=[agent], tasks=[task]).kickoff()
```

This replaces the console `human_input=True` prompt. The tool waits until the person
answers on their phone. A no, or no answer, tells the agent not to proceed. The
`external_id` is bound when you build the tool, never taken from the model, so a
prompt-injected agent cannot ask the wrong person.

CrewAI's own docs on this: [Human feedback in Flows](https://docs.crewai.com/en/learn/human-feedback-in-flows).

## Lower-level helpers

```python
from pushary_crewai import ask_human

d = ask_human("Approve this refund?", external_id="user_123", type="confirm")
if d["approved"]:
    issue_refund()
```

## API

- `connect(external_id, *, api_key=None, base_url=None)`: enroll an end-user's phone.
- `make_ask_human_tool(external_id, *, name=..., ...)`: a CrewAI `BaseTool` bound to that user.
- `ask_human(question, *, external_id, type="confirm", ...)`: blocking, returns the decision dict.
- `resolve_timestamped_pushary_callback(raw_body, signature, secret)`: verify the `Pushary-Signature` header (`TIMESTAMPED_SIGNATURE_HEADER`) and parse a callback for a durable path. Refuses a body-only signature and a timestamp more than 300 seconds from now, so a captured callback cannot be replayed.
- `resolve_pushary_callback(raw_body, signature, secret)`: the same without replay protection, kept for existing routes.
- `describe_answer(type, result)`, `is_affirmative(answer)`, `deterministic_key(parts)`, `TIMESTAMPED_SIGNATURE_HEADER`, `SIGNATURE_HEADER`.

## Example

The [basic example](examples/basic.py) gives an agent a blocking ask-human tool.

The [Flow example](examples/flow_feedback.py) uses CrewAI's native
`@human_feedback(provider=...)` path. It creates a Pushary decision, saves the
pending Flow, and exits. A later command reads the decision from Pushary and
resumes the same Flow. No model key or open worker is needed. Tested with
`crewai==1.15.22` and `pushary==2.1.1`.

```bash
python -m pip install -e . 'crewai==1.15.22'
export PUSHARY_API_KEY='your Partner server key'
export PUSHARY_EXTERNAL_ID='your enrolled customer ID'
export CREWAI_STORAGE_DIR="$(mktemp -d)"
python examples/flow_feedback.py start 'Send the release note'
# Answer on the connected phone. Copy flow_id and decision_id from the output.
python examples/flow_feedback.py resume FLOW_ID DECISION_ID \
  --database "$CREWAI_STORAGE_DIR/resumes.sqlite"
```

Keep `CREWAI_STORAGE_DIR` and the resume database across processes. A pending
decision returns `pending`; a decline or expiry returns `approved: false`.
The example checks the decision ID, exact question, Flow, and recipient before
resuming. Its SQLite claim prevents two local workers from resuming the same
Flow concurrently; a failed or interrupted resume stays claimed for manual
inspection. Use shared transactional storage across hosts.

The Flow only returns the review result. If you attach a business action,
bind its exact arguments and recipient in your application, and make the
action idempotent. Do not treat a model's approval claim or a direct call to
`flow.resume()` as authorization.

## Links

- [Human in the loop for CrewAI](https://pushary.com/human-in-the-loop-crewai?utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=readme): what your customer sees, with the full example.
- [CrewAI section of the adapters guide](https://pushary.com/docs/agents/adapters?utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=readme#crewai) in the Pushary docs.
- [Partner plan](https://pushary.com/partners?utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=readme), from $99 a month. All plans are on the [pricing page](https://pushary.com/pricing?utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=readme).
- [Browser demo](https://pushary.com/try?utm_source=github&utm_medium=oss-adapter&utm_campaign=pushary-crewai&utm_content=readme) of one approval.
- Other adapters: [LangGraph](https://github.com/Pushary/pushary-langgraph), [Pydantic AI](https://github.com/Pushary/pushary-pydantic-ai), [OpenAI Agents SDK](https://github.com/Pushary/pushary-openai-agents).

## License

MIT
