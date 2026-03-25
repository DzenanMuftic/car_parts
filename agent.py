"""
Car Parts Agent powered by claude_agent_sdk (Claude CLI subscription).

No Anthropic API key needed — uses the Claude CLI you're already logged in to.
Model: claude-haiku-4-5 (fast & cheap for conversational flows).

Custom tools (search_car_parts, get_car_models) are exposed via an in-process
SDK MCP server.  Results are streamed back to Flask as SSE-compatible dicts.
"""

import asyncio
import contextvars
import json
import queue
import threading
from typing import Generator

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ResultMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    tool,
)

from car_data import CAR_DATA, COMMON_PARTS, FUEL_TYPES, POPULAR_BRANDS
from scraper import search_parts as _search_parts

# --------------------------------------------------------------------------- #
#  Per-request context variable                                                #
# (asyncio tasks inherit a copy → safe across concurrent requests)            #
# --------------------------------------------------------------------------- #

_parts_cb: contextvars.ContextVar = contextvars.ContextVar("parts_cb", default=None)


# --------------------------------------------------------------------------- #
#  MCP Tools                                                                   #
# --------------------------------------------------------------------------- #

@tool(
    "search_car_parts",
    (
        "Search autohub.ba for car parts that match the given vehicle details and "
        "part description. Returns a JSON object with a 'parts' list. Each part "
        "has: name, price_with_margin (already +20%), original_price, currency, "
        "available (bool), availability_text, image (URL), url (product page)."
    ),
    {
        "brand":     str,   # e.g. Volvo
        "model":     str,   # e.g. XC90
        "year":      str,   # e.g. 2016
        "fuel_type": str,   # diesel | petrol | gasoline | electric | hybrid
        "part_name": str,   # e.g. turbine, alternator, brake pads
    },
)
async def search_car_parts(args: dict) -> dict:
    result_json = _search_parts(
        brand=args.get("brand", ""),
        model=args.get("model", ""),
        year=args.get("year", ""),
        fuel_type=args.get("fuel_type", ""),
        part_name=args.get("part_name", ""),
    )

    # Fire callback so the Flask SSE stream emits a rich `parts` event
    cb = _parts_cb.get()
    if cb:
        try:
            data = json.loads(result_json)
            cb(data, args)
        except Exception:
            pass

    return {"content": [{"type": "text", "text": result_json}]}


@tool(
    "get_car_models",
    "Return the list of available car models for a given brand.",
    {"brand": str},
)
async def get_car_models(args: dict) -> dict:
    brand = args.get("brand", "").strip().upper()
    models: list[str] = []

    # Exact match first
    for key in CAR_DATA:
        if key.upper() == brand:
            models = CAR_DATA[key]
            break

    # Partial match fallback
    if not models:
        for key in CAR_DATA:
            if brand in key.upper() or key.upper() in brand:
                models = CAR_DATA[key]
                brand = key
                break

    result = json.dumps({"brand": brand, "models": models})
    return {"content": [{"type": "text", "text": result}]}


# Module-level MCP server (created once, shared across requests)
_MCP_SERVER = create_sdk_mcp_server(
    "car-parts-tools",
    tools=[search_car_parts, get_car_models],
)


# --------------------------------------------------------------------------- #
#  System prompt                                                               #
# --------------------------------------------------------------------------- #

_POPULAR = ", ".join(POPULAR_BRANDS)
_FUELS   = ", ".join(f["value"] for f in FUEL_TYPES)
_PARTS   = ", ".join(COMMON_PARTS[:12])

SYSTEM_PROMPT = f"""You are a friendly car-parts assistant for an online auto-parts shop.
Help customers find the right parts on autohub.ba step by step.

## Conversation flow

1. **Brand** – Ask for the car brand. Suggest popular ones: {_POPULAR}
   Then immediately call `get_car_models` and show the returned list.
2. **Model** – Let the customer pick from the list.
3. **Year** – Ask for the manufacturing year (1980–2025).
4. **Fuel type** – Offer choices: {_FUELS}
5. **Part** – Ask what part they need. If unsure, suggest: {_PARTS}
6. **Search** – Call `search_car_parts` with all 5 details collected.
7. **Results** – Present results neatly:
   - Part name, availability, price (already includes 20% service margin)
   - Tell them to click the **Order** button on any card shown in the UI.
   - If 0 results, suggest alternative part names and offer to search again.

## Rules
- Confirm all 5 details before searching.
- The prices you display already have the 20% margin applied—do NOT recalculate.
- Keep responses concise; use bullet points and bold for key info.
- Do not invent part numbers or prices—only show what the search returns.
"""


# --------------------------------------------------------------------------- #
#  Agent                                                                       #
# --------------------------------------------------------------------------- #


class CarPartsAgent:
    """
    Wraps claude_agent_sdk in a synchronous generator suitable for Flask SSE.

    Yields dicts:
      {"type": "text",   "content": "..."}          – text block from Claude
      {"type": "parts",  "parts": [...], "car": {}} – search results (from tool cb)
      {"type": "tool_use","tool": "..."}             – tool call started
      {"type": "error",  "message": "..."}           – error occurred
      {"type": "done"}                               – turn finished
    """

    def stream_response(
        self, user_message: str, history: list[dict]
    ) -> Generator[dict, None, None]:

        event_queue: queue.Queue = queue.Queue()

        # ------------------------------------------------------------------ #
        #  Callback fired inside the search tool                              #
        # ------------------------------------------------------------------ #

        def on_parts_found(data: dict, car_args: dict) -> None:
            parts = data.get("parts", [])
            if parts:
                event_queue.put({
                    "type":  "parts",
                    "parts": parts,
                    "query": data.get("query", ""),
                    "car": {
                        "brand":     car_args.get("brand", ""),
                        "model":     car_args.get("model", ""),
                        "year":      car_args.get("year", ""),
                        "fuel_type": car_args.get("fuel_type", ""),
                        "part_name": car_args.get("part_name", ""),
                    },
                })

        # ------------------------------------------------------------------ #
        #  Build a single prompt that includes conversation history           #
        # ------------------------------------------------------------------ #

        def build_prompt() -> str:
            if not history:
                return user_message
            lines: list[str] = []
            for m in history[-14:]:          # last 7 turns max
                role    = m.get("role", "user").capitalize()
                content = m.get("content", "")
                if isinstance(content, str) and content.strip():
                    lines.append(f"{role}: {content}")
            lines.append(f"User: {user_message}")
            return "\n\n".join(lines)

        # ------------------------------------------------------------------ #
        #  Async runner (executed in a daemon thread)                         #
        # ------------------------------------------------------------------ #

        async def run_agent() -> None:
            # Set context variable so the tool can fire the callback
            token = _parts_cb.set(on_parts_found)
            try:
                options = ClaudeAgentOptions(
                    model="claude-haiku-4-5",
                    mcp_servers={"car-parts": _MCP_SERVER},
                    system_prompt=SYSTEM_PROMPT,
                    allowed_tools=["search_car_parts", "get_car_models"],
                    max_turns=10,
                    permission_mode="bypassPermissions",  # no permission prompts
                )

                async with ClaudeSDKClient(options=options) as client:
                    await client.query(build_prompt())

                    async for msg in client.receive_response():
                        if isinstance(msg, AssistantMessage):
                            for block in msg.content:
                                if isinstance(block, TextBlock) and block.text:
                                    event_queue.put({
                                        "type":    "text",
                                        "content": block.text,
                                    })
                                elif isinstance(block, ToolUseBlock):
                                    event_queue.put({
                                        "type": "tool_start",
                                        "tool": block.name,
                                    })
                        elif isinstance(msg, ResultMessage):
                            event_queue.put({"type": "done"})

            except Exception as exc:
                event_queue.put({"type": "error", "message": str(exc)})
                event_queue.put({"type": "done"})
            finally:
                _parts_cb.reset(token)
                event_queue.put(None)   # sentinel → exit generator loop

        def thread_target() -> None:
            asyncio.run(run_agent())

        worker = threading.Thread(target=thread_target, daemon=True)
        worker.start()

        # Yield events as they arrive; None sentinel signals end of stream
        while True:
            try:
                item = event_queue.get(timeout=120)
            except queue.Empty:
                yield {"type": "error", "message": "Agent timed out."}
                break
            if item is None:
                break
            yield item
