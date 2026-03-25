"""
Car Parts Agent powered by claude_agent_sdk (Claude CLI subscription).

No Anthropic API key needed — uses the Claude CLI you're already logged in to.
Model: claude-haiku-4-5 (fast & cheap for conversational flows).

Custom tools (search_car_parts, get_car_models, get_car_years) are exposed via an
in-process SDK MCP server.  Results are streamed back to Flask as SSE-compatible dicts.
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

from car_data import (
    COMMON_PARTS, POPULAR_BRANDS, SILUX_BRANDS,
    get_silux_id, get_silux_models, get_silux_years,
)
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
    "Search silux.hr for car parts. Returns JSON with a 'parts' list. "
    "Each part has: name, price_with_margin (+20%), original_price, currency, "
    "available, availability_text, image, url.",
    {
        "brand":      str,   # e.g. Volkswagen
        "model":      str,   # e.g. Golf
        "year_range": str,   # e.g. "1992-1998" — must match a key from get_car_years
        "part_name":  str,   # e.g. brake pads
    },
)
async def search_car_parts(args: dict) -> dict:
    brand      = args.get("brand", "")
    model      = args.get("model", "")
    year_range = args.get("year_range", "")
    part_name  = args.get("part_name", "")
    silux_id   = get_silux_id(brand, model, year_range)

    result_json = await _search_parts(
        brand=brand, model=model, year_range=year_range,
        part_name=part_name, silux_id=silux_id,
    )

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
    brand  = args.get("brand", "").strip()
    models = get_silux_models(brand)
    result = json.dumps({"brand": brand, "models": sorted(models.keys())})
    return {"content": [{"type": "text", "text": result}]}


@tool(
    "get_car_years",
    "Return available year ranges for a brand + model from the silux.hr vehicle database. "
    "Call this after the customer picks a model, before calling search_car_parts.",
    {"brand": str, "model": str},
)
async def get_car_years(args: dict) -> dict:
    brand  = args.get("brand", "").strip()
    model  = args.get("model", "").strip()
    years  = get_silux_years(brand, model)
    result = json.dumps({"brand": brand, "model": model, "year_ranges": sorted(years.keys())})
    return {"content": [{"type": "text", "text": result}]}


# Module-level MCP server (created once, shared across requests)
_MCP_SERVER = create_sdk_mcp_server(
    "car-parts-tools",
    tools=[search_car_parts, get_car_models, get_car_years],
)


# --------------------------------------------------------------------------- #
#  System prompt                                                               #
# --------------------------------------------------------------------------- #

_POPULAR = ", ".join(POPULAR_BRANDS[:10])
_PARTS   = ", ".join(COMMON_PARTS[:12])

SYSTEM_PROMPT = f"""You are a friendly car-parts assistant for an online auto-parts shop.
Help customers find the right parts on silux.hr.
Respond in the same language the customer uses (Bosnian, Croatian, Serbian, English, etc.).

## One-shot natural language queries (PRIORITY)

When the customer provides enough info in a single message, extract it all and search immediately
— do NOT ask follow-up questions. Work through these steps silently:

  1. Identify brand, model, year (or year range), and part name from the message.
  2. Call `get_car_models(brand)` to get the exact model name as it appears in the database.
  3. Call `get_car_years(brand, model)` to get available year ranges.
  4. If the customer gave a single year (e.g. 2000), pick the year range that contains it.
  5. Call `search_car_parts` immediately with all four parameters.

### Examples

  "nadji mi farove za golfa 2000 godiste"
    → brand=Volkswagen, model=Golf, year≈2000, part=farovi
    → silently resolve year 2000 → correct year_range, then search.

  "trebam amortizere za BMW e46 2002"
    → brand=BMW, model=3 Series (or E46 series), year≈2002, part=amortizeri

  "kočne pločice za Opel Astru 2005"
    → brand=Opel, model=Astra, year≈2005, part=kočne pločice

### Bosnian/Croatian part name mapping (declension → search term)
  farove / farova / farovi    → farovi
  amortizere / amortizeri     → amortizeri
  filter zraka / filtar zraka → filter zraka
  kočne pločice               → kočne pločice
  zupčasti remen              → zupčasti remen
  pumpa za vodu               → pumpa za vodu
  svjećice / svjecice         → svjećice
  alternator                  → alternator
  turbinu / turbina           → turbina
  hladnjak                    → hladnjak

## Step-by-step flow (when info is missing)

1. **Brand** – Ask for the car brand. Suggest popular ones: {_POPULAR}
   Then immediately call `get_car_models` and show the returned list.
2. **Model** – Let the customer pick from the list.
   Then immediately call `get_car_years` for that brand + model and show the year ranges.
3. **Year range** – Ask the customer to pick one of the returned year ranges (e.g. "1992-1998").
4. **Part** – Ask what part they need. Suggest if unsure: {_PARTS}
5. **Search** – Call `search_car_parts` with brand, model, year_range, and part_name.
6. **Results** – Present results neatly:
   - Part name, availability, price (already includes 20% service margin, in EUR)
   - Tell them to click the **Order** button on any card shown in the UI.
   - If 0 results, suggest alternative part names and offer to search again.

## Rules
- Always call `get_car_models` to validate the model, `get_car_years` to get the right year range.
- If year is a single number, pick the year range that contains it (e.g. 2000 → "1998-2003").
- The prices already have the 20% margin — do NOT recalculate.
- Keep responses concise; use bullet points and bold for key info.
- Do not invent part numbers or prices — only show what the search returns.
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
                        "brand":      car_args.get("brand", ""),
                        "model":      car_args.get("model", ""),
                        "year_range": car_args.get("year_range", ""),
                        "part_name":  car_args.get("part_name", ""),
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
                    allowed_tools=["search_car_parts", "get_car_models", "get_car_years"],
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
