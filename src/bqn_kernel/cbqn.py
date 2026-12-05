"""The public CBQN C API, used only in the worker process."""

from contextlib import contextmanager
import ctypes as C
from ctypes.util import find_library
import os
from pathlib import Path
import sys

from .render import display

VALUE = C.c_uint64
SIZE = C.c_size_t
CODEPOINT = C.c_uint32
BOUND_FUNCTION = C.CFUNCTYPE(VALUE, VALUE, VALUE)
MAX_FORMAT_ITEMS = 512
MAX_TRACES = 32
DIRECT_CHARACTER_TYPES = {5, 6, 7}  # elt_c8, elt_c16, elt_c32 in bqnffi.h.

EVALUATOR = """
{
  note ← 𝕩
  Trace ← {
    𝕊𝕩: Note ⟨"Trace",𝕩⟩ ⋄ 𝕩
    ;
    𝕨𝕊𝕩: Note ⟨𝕨,𝕩⟩ ⋄ 𝕩
  }
  repl ← •ReBQN {repl⇐"loose", system⇐•listsys∾⟨"trace"‿Trace⟩}
  base ← •wdpath
  {⟨1,⟨base,𝕨,⟨⟩⟩ Repl 𝕩⟩}⎊{𝕨𝕊𝕩: ⟨0,•CurrentError 𝕩⟩}
}
"""


def library():
    configured = os.environ.get("BQN_KERNEL_CBQN_LIB")
    if configured:
        return C.CDLL(str(Path(configured).expanduser().resolve()))
    filename = "libcbqn.dylib" if sys.platform == "darwin" else "libcbqn.so"
    bundled = Path(__file__).parent / "_native" / filename
    if bundled.is_file():
        return C.CDLL(str(bundled))
    candidates = [find_library("cbqn")]
    candidates.append(filename)
    for candidate in filter(None, candidates):
        try:
            return C.CDLL(candidate)
        except OSError:
            pass
    raise OSError(
        "Install a platform wheel or set BQN_KERNEL_CBQN_LIB "
        "to the absolute path of the CBQN shared library."
    )


class CBQN:
    def __init__(self, trace_callback=None):
        self.trace_callback = trace_callback
        lib = self.lib = library()
        for name, result, args in (
            ("init", None, []),
            ("free", None, [VALUE]),
            ("evalCStr", VALUE, [C.c_char_p]),
            ("call1", VALUE, [VALUE, VALUE]),
            ("call2", VALUE, [VALUE, VALUE, VALUE]),
            ("makeUTF8Str", VALUE, [SIZE, C.c_char_p]),
            ("makeBoundFn1", VALUE, [BOUND_FUNCTION, VALUE]),
            ("makeF64", VALUE, [C.c_double]),
            ("pick", VALUE, [VALUE, SIZE]),
            ("bound", SIZE, [VALUE]),
            ("rank", SIZE, [VALUE]),
            ("shape", None, [VALUE, C.POINTER(SIZE)]),
            ("type", C.c_int, [VALUE]),
            ("directArrType", C.c_int, [VALUE]),
            ("readF64", C.c_double, [VALUE]),
            ("readChar", CODEPOINT, [VALUE]),
            ("readC32Arr", None, [VALUE, C.POINTER(CODEPOINT)]),
        ):
            function = getattr(lib, "bqn_" + name)
            function.restype = result
            function.argtypes = args
        lib.bqn_init()
        self.formatter = lib.bqn_evalCStr('({•Fmt 𝕩}⎊{"<unprintable>"⊣𝕩})'.encode())
        self.check_characters = lib.bqn_evalCStr("{∧´2=•Type¨𝕩}".encode())
        self.traces = []
        self.trace_overflow = False
        # The Python callback must remain alive for as long as CBQN holds it.
        self.callback = BOUND_FUNCTION(self.note)
        with self.owned(lib.bqn_makeF64(0)) as zero:
            with self.owned(lib.bqn_makeBoundFn1(self.callback, zero)) as note:
                with self.owned(lib.bqn_evalCStr(EVALUATOR.encode())) as factory:
                    self.evaluator = lib.bqn_call1(factory, note)

    @contextmanager
    def owned(self, value):
        try:
            yield value
        finally:
            self.lib.bqn_free(value)

    def text_value(self, text):
        encoded = text.encode()
        return self.lib.bqn_makeUTF8Str(len(encoded), encoded)

    def item(self, value, index):
        return self.owned(self.lib.bqn_pick(value, index))

    def shape(self, value):
        if self.lib.bqn_type(value) != 0:
            return None
        dims = (SIZE * self.lib.bqn_rank(value))()
        self.lib.bqn_shape(value, dims)
        return tuple(dims)

    def is_string(self, value, shape):
        if shape is None or len(shape) != 1:
            return False
        if self.lib.bqn_directArrType(value) in DIRECT_CHARACTER_TYPES:
            return True
        if shape[0] > MAX_FORMAT_ITEMS:
            return False
        with self.owned(self.lib.bqn_call1(self.check_characters, value)) as result:
            return bool(self.lib.bqn_readF64(result))

    def string(self, value):
        chars = (CODEPOINT * self.lib.bqn_bound(value))()
        self.lib.bqn_readC32Arr(value, chars)
        return "".join(map(self.character, chars))

    @staticmethod
    def character(codepoint):
        if codepoint > 0x10FFFF or 0xD800 <= codepoint <= 0xDFFF:
            return "�"
        return chr(codepoint)

    def format_native(self, value):
        with self.owned(self.lib.bqn_call1(self.formatter, value)) as result:
            return self.string(result)

    def fits(self, value, budget, depth=8):
        """Charge nested arrays against one budget before calling the native formatter."""
        budget -= 1
        if budget < 0 or self.lib.bqn_type(value) != 0:
            return budget
        size = self.lib.bqn_bound(value)
        if size > budget or not depth:
            return -1
        if self.lib.bqn_directArrType(value):
            return budget - size
        for index in range(size):
            with self.item(value, index) as child:
                budget = self.fits(child, budget, depth - 1)
            if budget < 0:
                break
        return budget

    def format(self, value, budget=MAX_FORMAT_ITEMS):
        if self.fits(value, budget) >= 0:
            return self.format_native(value)
        shape = self.shape(value)
        if self.is_string(value, shape):
            chars = []
            for index in range(min(budget - 1, shape[0], 120)):
                with self.item(value, index) as child:
                    chars.append(self.character(self.lib.bqn_readChar(child)))
            with self.owned(self.text_value("".join(chars))) as prefix:
                return f"{self.format_native(prefix)}… ({shape[0]} characters)"
        dimensions = " × ".join(map(str, shape)) if shape else "scalar"
        return f"[array, shape {dimensions}]"

    def error_text(self, value):
        shape = self.shape(value)
        if self.is_string(value, shape) and shape[0] <= 8192:
            return self.string(value)
        return self.format(value)

    def note(self, bound, args):
        # A ctypes callback must always return a valid BQNV and consume its inputs.
        try:
            with self.owned(bound), self.owned(args):
                if len(self.traces) == MAX_TRACES:
                    self.trace_overflow = True
                else:
                    with self.item(args, 0) as label, self.item(args, 1) as value:
                        name = self.error_text(label)[:120]
                        self.record_trace(display(self, value, label=name))
        except Exception:
            if len(self.traces) < MAX_TRACES:
                self.record_trace({"data": {"text/plain": "[Trace rendering failed]"}, "metadata": {}})
        return self.lib.bqn_makeF64(0)

    def record_trace(self, content):
        self.traces.append(content)
        if self.trace_callback is not None:
            self.trace_callback(content)

    def evaluate(self, code, name):
        self.traces = []
        self.trace_overflow = False
        with self.owned(self.text_value(code)) as source, self.owned(self.text_value(name)) as cell:
            with self.owned(self.lib.bqn_call2(self.evaluator, cell, source)) as result:
                with self.item(result, 0) as status, self.item(result, 1) as value:
                    if self.lib.bqn_readF64(status):
                        reply = display(self, value)
                    else:
                        reply = {"error": self.error_text(value)}
        if self.trace_overflow:
            self.record_trace({"data": {"text/plain": "[Further trace output omitted]"}, "metadata": {}})
        return {**reply, "traces": self.traces}
