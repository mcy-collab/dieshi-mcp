"""Fixed local-only BGE encoder. No download or execution of model code.

Use the Qdrant bge-small-zh-v1.5 ONNX snapshot 46fbe35f..., from the same
dependency lineage as the earlier memory service. Assets are not bundled.
"""
import hashlib
from pathlib import Path
from .semantic import require

MODEL_SHA="1294ea4b6331115a353d81f96b85e8c8d7fdcc284453d5b2fab5b016230aad38"
TOK_SHA="48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"


def _asset(p,sha,bound):
    require(p.is_file() and p.stat().st_size<=bound)
    content=p.read_bytes()
    require(hashlib.sha256(content).hexdigest()==sha,"本地向量文件与已核验版本不同。")
    return content


class LocalBGE:
    """Trusted optional Python runtime with onnxruntime, numpy and tokenizers."""
    metric="bge-zh-v1.5-cls"
    def __init__(self,assets):
        import onnxruntime as rt
        from tokenizers import Tokenizer
        rt.disable_telemetry_events()
        directory=Path(assets)
        require(directory.is_absolute() and directory.is_dir())
        self.tok=Tokenizer.from_buffer(_asset(directory/"tokenizer.json",TOK_SHA,500000))
        self.tok.enable_padding(pad_id=0,pad_token="[PAD]")
        options=rt.SessionOptions()
        options.intra_op_num_threads=2
        options.inter_op_num_threads=1
        self.model=rt.InferenceSession(_asset(directory/"model_optimized.onnx",MODEL_SHA,100_000_000),
            sess_options=options,providers=["CPUExecutionProvider"])

    def __call__(self,texts):
        import numpy as np
        require(0<len(texts)<=256 and all(type(t) is str and 0<len(t.encode())<=512 for t in texts))
        output=[]
        for i in range(0,len(texts),16):
            tokens=self.tok.encode_batch(texts[i:i+16])
            require(all(0<len(t.ids)<=512 for t in tokens))
            batch={key:np.asarray([getattr(t,attr) for t in tokens],dtype=np.int64)
                   for key,attr in (("input_ids","ids"),("attention_mask","attention_mask"),
                                    ("token_type_ids","type_ids"))}
            part=self.model.run(["last_hidden_state"],batch)[0]
            require(part.shape[0]==len(tokens) and part.shape[2]==512)
            output.extend(part[:,0,:].tolist())
        return output
