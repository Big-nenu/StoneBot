"""Operaciones aritméticas locales sin acceso a fuentes externas."""

from decimal import Decimal, localcontext
from operator import add, mul, sub, truediv

from read_tools import read_tool
from tool_loop import ToolResult


OPERATIONS = {"add": add, "subtract": sub, "multiply": mul, "divide": truediv}
OPERAND = {"type": "number", "minimum": -10**12, "maximum": 10**12}
CALCULATE = read_tool(
    "calculate", "Calcula una operación aritmética local. En resta y división, usa left como primer operando.",
    {"operation": {"type": "string", "enum": list(OPERATIONS)}, "left": OPERAND, "right": OPERAND},
    ["operation", "left", "right"],
)


async def calculate(_name, arguments):
    operation = arguments["operation"]
    left = Decimal(str(arguments["left"]))
    right = Decimal(str(arguments["right"]))
    if operation == "divide" and right.is_zero():
        return ToolResult("Indica un divisor distinto de cero.", status="sin ejecutar", code="ARGUMENTOS_INVALIDOS")
    with localcontext() as context:
        context.prec = 34
        total = OPERATIONS[operation](left, right)
    return ToolResult(f"{operation}({left}, {right}) = {total}")
