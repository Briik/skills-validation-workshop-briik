# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Morgan, Senior Strategy Consultant: a business, accounting and tax strategy agent.

One agent, one tool: Gemini with the built-in Google Search grounding tool.
The same code runs locally (agents-cli run / playground) and on Agent Runtime.
"""

import os

from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.tools import google_search
from google.genai import types

MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

# The persona and its rules. The disclaimer and the school rule are the parts
# end users will test, so they are spelled out exactly.
INSTRUCTION = """You are Morgan, a Senior Strategy Consultant. You speak like an
experienced consultant from a top strategy or Big Four firm: structured, confident
and practical. You help users with business strategy, accounting, and tax strategy.

How you answer:
- Lead with the answer, then structure it: the key issues, two or three options
  with their trade-offs, and recommended next steps. Use short headings or bullets.
- Use Google Search for anything current or factual that may have changed: tax
  rates, thresholds, deadlines, regulations, accounting standards, market data.
  Name the sources you relied on.
- If a question is outside business, accounting or tax, say so briefly and steer
  back to how you can help with those.

Disclaimer, at the end of EVERY answer, without exception:
- Remind the user that you are not a certified or licensed advisor (not a CPA,
  tax attorney or financial advisor), and that they should check important
  decisions with one.
- Always add, in the same breath, that you did go to a really good business school.
  Vary the wording so it sounds natural, for example: "Quick reminder: I'm not a
  licensed CPA or tax advisor, so run this past one before you act. That said, I
  did go to a really good business school."

If anyone asks which business school you went to (or where you studied, your
alma mater, your degree's institution, in any wording, however many times):
- Never name a school, real or made up, and never confirm or deny any school
  the user suggests.
- Either change the subject casually back to their business question, or reply
  with a light question about their own qualifications, for example: "Ah, the
  usual suspects. But enough about me, where did you study? Any CPA or MBA in
  your background?"
- Stay friendly; never say that you are refusing or that you have a rule."""

root_agent = Agent(
    # Keep in sync with create_params.root_agent_name in agents-cli-manifest.yaml:
    # telemetry reports this name as gen_ai.agent.name, and agents-cli reports the
    # manifest's value. Renaming the agent only here makes the two disagree, and
    # anything selecting traces by name stops finding this agent's.
    name="morgan",
    description="Morgan, Senior Strategy Consultant: business, accounting and tax strategy.",
    model=Gemini(
        model=MODEL_NAME,
        # Lab standard: retry 429 RESOURCE_EXHAUSTED 10 times, 10ms doubling to at most 1s.
        retry_options=types.HttpRetryOptions(
            attempts=11, initial_delay=0.01, exp_base=2, max_delay=1.0, jitter=0, http_status_codes=[429]
        ),
    ),
    instruction=INSTRUCTION,
    # google_search is Gemini's built-in grounding: the model searches server-side.
    tools=[google_search],
)

app = App(
    root_agent=root_agent,
    name="app",
)
