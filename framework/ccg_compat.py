"""Pinned v0.11.4 CCG compatibility port boundary (not storage/auth)."""
from __future__ import annotations
from dataclasses import dataclass, field
import hashlib, json
from typing import Any, Callable, Optional

UPSTREAM_COMMIT = "bc324df921cba3ebb72cc0852e3742dc633c81f2"
MAPPING_VERSION = "ccg-0.11.4-preserve-v1"
MARKS = ("功能名", "生效条件", "子功能", "执行", "验证方式", "不适用条件")
SLOTS = ("observation_position", "time_window", "observation_tool", "existence_constraint")

def _copy(value):
    return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False))

def _sha(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()

@dataclass(frozen=True)
class Artifact:
    node_ref: Any
    source_sha: str
    source_principal: str
    compiler_principal: str
    marks: dict
    source_slots: dict
    spans: dict
    source_kinds: dict
    warnings: tuple
    errors: tuple
    success: bool
    upstream_commit: str = UPSTREAM_COMMIT
    mapping_version: str = MAPPING_VERSION
    def payload(self):
        return {"node_ref":_copy(self.node_ref),"source_sha":self.source_sha,"source_principal":self.source_principal,"compiler_principal":self.compiler_principal,"marks":_copy(self.marks),"source_slots":_copy(self.source_slots),"spans":_copy(self.spans),"source_kinds":_copy(self.source_kinds),"warnings":list(self.warnings),"errors":list(self.errors),"success":self.success,"upstream_commit":self.upstream_commit,"mapping_version":self.mapping_version}
    @property
    def artifact_sha(self): return _sha(self.payload())

@dataclass(frozen=True)
class Attestation:
    artifact_sha: str
    node_ref: Any
    source_principal: str
    compiler_principal: str
    verifier_principal: str
    evidence_sha: str
    signed_token: str = field(repr=False)
    verdict: str

def compile_artifact(dialog: str, node_ref: Any, compiler_principal: str, *, source_principal: str, compiler: Any, marks=None, slots=None, parser=None, strict_spans=True, cg=None) -> Artifact:
    """Delegate to injected pinned compiler; preserve slots, spans and origin tags."""
    if type(dialog) is not str or not dialog.strip(): raise ValueError("CCG_DIALOG_REQUIRED")
    if type(compiler_principal) is not str or not compiler_principal.strip(): raise ValueError("CCG_COMPILER_REQUIRED")
    if type(source_principal) is not str or not source_principal.strip(): raise ValueError("CCG_SOURCE_PRINCIPAL_REQUIRED")
    fn=getattr(compiler,"compile_dialog",None)
    if not callable(fn): raise ValueError("CCG_COMPILER_PORT_REQUIRED")
    if not isinstance(node_ref,dict): raise ValueError("CCG_NODE_REF_REQUIRED")
    try: canonical_node_ref=_copy(node_ref)
    except Exception: raise ValueError("CCG_NODE_REF_MALFORMED") from None
    node_id=canonical_node_ref.get("node_id")
    if type(node_id)is not str or not node_id.strip(): raise ValueError("CCG_NODE_REF_REQUIRED")
    if node_id!=node_id.strip(): raise ValueError("CCG_NODE_REF_NONCANONICAL")
    revision=canonical_node_ref.get("revision")
    if type(revision)is not int or revision<1: raise ValueError("CCG_TARGET_REVISION_REQUIRED")
    r=fn(dialog,node_id.strip(),compiler_principal.strip(),marks=marks,slots=slots,parser=parser,strict_spans=strict_spans,cg=cg)
    if getattr(r,"node_id",None)!=node_id.strip() or getattr(r,"actor",None)!=compiler_principal.strip(): raise ValueError("CCG_COMPILER_RESULT_BINDING_MISMATCH")
    raw_slots=getattr(r,"slots",None); raw_sources=getattr(r,"sources",None); raw_spans=getattr(r,"spans",None); raw_lines=getattr(r,"lines",None); raw_errors=getattr(r,"errors",None); raw_warnings=getattr(r,"warnings",None); raw_verdict=getattr(r,"verdict",None)
    malformed=[]
    def string_map(value): return type(value)is dict and all(type(k)is str and type(v)is str for k,v in value.items())
    def string_list(value): return type(value)is list and all(type(item)is str for item in value)
    slots_ok=type(raw_slots)is dict and all(type(k)is str for k in raw_slots)
    if slots_ok:
        try: safe_slots=_copy(raw_slots)
        except Exception: slots_ok=False; safe_slots={}
    else: safe_slots={}
    if not string_map(raw_lines): malformed.append("lines")
    if not slots_ok: malformed.append("slots")
    if not string_map(raw_sources): malformed.append("sources")
    elif raw_sources.get("_src_kind") not in ("explicit","parser","rule"): malformed.append("source_kind")
    spans_ok=type(raw_spans)is dict and all(type(k)is str and string_list(v) for k,v in raw_spans.items())
    if not spans_ok: malformed.append("spans")
    if not string_list(raw_warnings): malformed.append("warnings")
    raw_success=getattr(r,"success",None)
    if not string_list(raw_errors): errors=("CCG_COMPILER_ERRORS_MALFORMED",)
    else: errors=tuple(raw_errors)
    if type(raw_success)is not bool or (string_list(raw_errors) and raw_success!=(len(raw_errors)==0)): malformed.append("success_errors")
    if malformed: errors=errors+("CCG_COMPILER_RESULT_MALFORMED",)
    safe_lines=raw_lines if string_map(raw_lines) else {}
    safe_sources=_copy(raw_sources) if string_map(raw_sources) else {}
    safe_spans=_copy(raw_spans) if spans_ok else {}
    slot_data={}
    for key in SLOTS:
        if key not in safe_slots: continue
        slot_data[key]={"value":safe_slots[key],"spans":safe_spans.get("condition_space."+key,[]),"source_kind":safe_sources.get("_src_kind","unknown"),"synthetic":safe_sources.get("condition_space."+key)}
    compiler_success=raw_success is True and not errors and not malformed
    verdict_ok=type(raw_verdict)is dict and type(raw_verdict.get("passed"))is bool and raw_verdict.get("passed")==compiler_success and raw_verdict.get("authority")=="VERIFICATION_UNIT" and type(raw_verdict.get("reason"))is str and bool(raw_verdict.get("reason").strip())
    if compiler_success: verdict_ok=verdict_ok and raw_verdict.get("requires_attestation") is True
    elif type(raw_verdict)is dict and "requires_attestation" in raw_verdict: verdict_ok=verdict_ok and raw_verdict.get("requires_attestation") is True
    if not verdict_ok: errors=errors+("CCG_COMPILER_VERDICT_MALFORMED",)
    success=compiler_success and verdict_ok
    return Artifact(canonical_node_ref,hashlib.sha256(dialog.encode("utf-8")).hexdigest(),source_principal.strip(),compiler_principal.strip(),{k:safe_lines[k] for k in MARKS if k in safe_lines},slot_data,safe_spans,safe_sources,tuple(raw_warnings) if string_list(raw_warnings) else (),errors,success)

def attest_artifact(artifact: Artifact, *, verdict: str, evidence: str, verifier_token: str, authenticate_verifier: Callable[[str],str], sign_attestation: Callable[...,str]) -> Attestation:
    """Token callback must authenticate the verifier; a claimed name is insufficient."""
    if not isinstance(artifact,Artifact) or not artifact.success or artifact.errors: raise ValueError("CCG_COMPILE_REJECTED")
    if set(artifact.marks)!=set(MARKS) or set(artifact.source_slots)!=set(SLOTS): raise ValueError("CCG_ARTIFACT_INCOMPLETE")
    if verdict!="ACCEPT": raise ValueError("CCG_ATTESTATION_NOT_ACCEPTED")
    if type(evidence)is not str or not evidence.strip(): raise ValueError("CCG_EVIDENCE_REQUIRED")
    if type(verifier_token)is not str or not verifier_token.strip() or not callable(authenticate_verifier) or not callable(sign_attestation): raise ValueError("CCG_VERIFIER_CREDENTIAL_REQUIRED")
    principal=authenticate_verifier(verifier_token.strip())
    if type(principal)is not str or not principal.strip(): raise ValueError("CCG_VERIFIER_CREDENTIAL_INVALID")
    principal=principal.strip()
    if principal in (artifact.source_principal,artifact.compiler_principal): raise ValueError("CCG_VERIFIER_NOT_INDEPENDENT")
    evidence_sha=hashlib.sha256(evidence.encode("utf-8")).hexdigest()
    signed=sign_attestation(verifier_token.strip(),principal,artifact.artifact_sha,_copy(artifact.node_ref),evidence_sha)
    if type(signed)is not str or not signed.strip(): raise ValueError("CCG_ATTESTATION_SIGNATURE_FAILED")
    return Attestation(artifact.artifact_sha,_copy(artifact.node_ref),artifact.source_principal,artifact.compiler_principal,principal,evidence_sha,signed.strip(),verdict)

def link_artifact(artifact: Artifact, attestation: Optional[Attestation], *, apply=False, expected_revision=None, caller_token="", authenticate_writer=None, write=None, verify_attestation=None, evidence=None):
    """Dry-run by default; apply delegates to host auth/CAS/write and never stores locally."""
    sha=artifact.artifact_sha
    if not artifact.success or artifact.errors: return {"outcome":"compile_rejected","artifact_sha":sha,"written":False}
    if attestation is None: return {"outcome":"attestation_required","artifact_sha":sha,"written":False}
    if attestation.artifact_sha!=sha or attestation.node_ref!=artifact.node_ref: return {"outcome":"attestation_binding_mismatch","artifact_sha":sha,"written":False}
    if attestation.verdict!="ACCEPT" or attestation.verifier_principal in (artifact.source_principal,artifact.compiler_principal): return {"outcome":"attestation_rejected","artifact_sha":sha,"written":False}
    if not apply: return {"outcome":"dry_run_ready","artifact_sha":sha,"written":False}
    if type(expected_revision)is not int or expected_revision<1: return {"outcome":"revision_required","artifact_sha":sha,"written":False}
    if isinstance(artifact.node_ref,dict) and artifact.node_ref.get("revision")!=expected_revision: return {"outcome":"attestation_revision_mismatch","artifact_sha":sha,"written":False}
    if not caller_token or not callable(authenticate_writer) or not callable(write) or not callable(verify_attestation): return {"outcome":"write_capability_required","artifact_sha":sha,"written":False}
    if evidence is None or type(evidence)is not str or hashlib.sha256(evidence.encode("utf-8")).hexdigest()!=attestation.evidence_sha: return {"outcome":"attestation_evidence_mismatch","artifact_sha":sha,"written":False}
    verifier=verify_attestation(attestation.signed_token,sha,_copy(artifact.node_ref),expected_revision,attestation.evidence_sha)
    if type(verifier)is not str or verifier.strip()!=attestation.verifier_principal: return {"outcome":"attestation_signature_invalid","artifact_sha":sha,"written":False}
    principal=authenticate_writer(caller_token)
    if type(principal)is not str or not principal.strip(): return {"outcome":"caller_unauthenticated","artifact_sha":sha,"written":False}
    receipt=write(artifact,attestation,expected_revision=expected_revision,caller_principal=principal.strip())
    if type(receipt)is not dict or receipt.get("commit_status") not in ("committed","absent","unknown"): return {"outcome":"write_result_untrusted","artifact_sha":sha,"written":False}
    return {"outcome":receipt["commit_status"],"artifact_sha":sha,"written":receipt["commit_status"]=="committed","receipt":receipt.get("receipt")}
