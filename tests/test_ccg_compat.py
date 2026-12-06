import hashlib, unittest
from types import SimpleNamespace
from framework.ccg_compat import MARKS,SLOTS,compile_artifact,attest_artifact,link_artifact

DIALOG="trusted literal source"
class Compiler:
 def compile_dialog(self,dialog,node_id,actor,**kwargs):
  return SimpleNamespace(success=True,node_id=node_id,actor=actor,lines={k:"line-"+k for k in MARKS},slots={k:([0,9999999999] if k=="time_window" else "slot-"+k) for k in SLOTS},spans={"condition_space."+k:["span-"+k] for k in SLOTS},sources={"_src_kind":"rule","condition_space.time_window":"full_time_window"},warnings=[],errors=[],verdict={"passed":True,"reason":"ok","authority":"VERIFICATION_UNIT","requires_attestation":True})
def make(): return compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=Compiler())
def auth(_): return "reviewer"
def sign(token,principal,sha,node,evidence): return "signature:"+principal+":"+sha+":"+str(node["revision"])+":"+evidence
def verify(token,sha,node,revision,evidence_sha):
 expected="signature:reviewer:"+sha+":"+str(revision)+":"+evidence_sha
 return "reviewer" if node["revision"]==revision and token==expected else ""
def attest_kwargs(): return {"authenticate_verifier":auth,"sign_attestation":sign}
class CcgCompatTests(unittest.TestCase):
 def test_preserves_all_legacy_fields_and_hash(self):
  a=make(); self.assertEqual(set(a.source_slots),set(SLOTS)); self.assertEqual(set(a.marks),set(MARKS)); self.assertEqual(a.source_slots["time_window"]["source_kind"],"rule"); self.assertEqual(a.source_slots["time_window"]["synthetic"],"full_time_window"); self.assertEqual(a.source_slots["observation_tool"]["source_kind"],"rule"); self.assertIsNone(a.source_slots["observation_tool"]["synthetic"]); self.assertEqual(a.source_slots["observation_tool"]["spans"],["span-observation_tool"]); self.assertEqual(a.source_sha,hashlib.sha256(DIALOG.encode()).hexdigest())
 def test_compiler_result_identity_must_match_request(self):
  class WrongNodeCompiler(Compiler):
   def compile_dialog(self,*args,**kwargs):
    result=super().compile_dialog(*args,**kwargs); result.node_id="other-node"; return result
  class WrongActorCompiler(Compiler):
   def compile_dialog(self,*args,**kwargs):
    result=super().compile_dialog(*args,**kwargs); result.actor="other-compiler"; return result
  for compiler in (WrongNodeCompiler(),WrongActorCompiler()):
   with self.assertRaisesRegex(ValueError,"CCG_COMPILER_RESULT_BINDING_MISMATCH"): compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=compiler)
 def test_compiler_source_kind_is_preserved_independently(self):
  for source_kind in ("explicit","parser","rule"):
   class TaggedCompiler(Compiler):
    def compile_dialog(self,*args,**kwargs):
     result=super().compile_dialog(*args,**kwargs); result.sources["_src_kind"]=source_kind; return result
   artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=TaggedCompiler())
   self.assertEqual({slot["source_kind"] for slot in artifact.source_slots.values()},{source_kind})
   self.assertEqual(artifact.source_slots["time_window"]["synthetic"],"full_time_window")
 def test_truthy_non_boolean_compile_success_is_rejected(self):
  class MalformedCompiler(Compiler):
   def compile_dialog(self,*args,**kwargs):
    result=super().compile_dialog(*args,**kwargs); result.success="false"; return result
  artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=MalformedCompiler())
  self.assertFalse(artifact.success)
  with self.assertRaisesRegex(ValueError,"CCG_COMPILE_REJECTED"): attest_artifact(artifact,verdict="ACCEPT",evidence="review",verifier_token="token",**attest_kwargs())
 def test_compile_success_requires_matching_independent_verdict(self):
  for verdict in ({"passed":False,"reason":"no","authority":"VERIFICATION_UNIT","requires_attestation":True},{"passed":True,"reason":"ok","authority":"VERIFICATION_UNIT"}):
   class InconsistentVerdictCompiler(Compiler):
    def compile_dialog(self,*args,**kwargs):
     result=super().compile_dialog(*args,**kwargs); result.verdict=verdict; return result
   artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=InconsistentVerdictCompiler())
   self.assertFalse(artifact.success); self.assertIn("CCG_COMPILER_VERDICT_MALFORMED",artifact.errors)
   with self.assertRaisesRegex(ValueError,"CCG_COMPILE_REJECTED"): attest_artifact(artifact,verdict="ACCEPT",evidence="review",verifier_token="token",**attest_kwargs())
 def test_failed_compile_still_requires_structured_verdict(self):
  class MissingFailedVerdictCompiler(Compiler):
   def compile_dialog(self,*args,**kwargs):
    result=super().compile_dialog(*args,**kwargs); result.success=False; result.errors=["E001 failed"]; result.verdict=None; return result
  artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=MissingFailedVerdictCompiler())
  self.assertFalse(artifact.success); self.assertIn("CCG_COMPILER_VERDICT_MALFORMED",artifact.errors)
  with self.assertRaisesRegex(ValueError,"CCG_COMPILE_REJECTED"): attest_artifact(artifact,verdict="ACCEPT",evidence="review",verifier_token="token",**attest_kwargs())
 def test_compile_success_flag_matches_error_list(self):
  for success,errors in ((False,[]),(True,["E001 mismatch"])):
   class InconsistentSuccessCompiler(Compiler):
    def compile_dialog(self,*args,**kwargs):
     result=super().compile_dialog(*args,**kwargs); result.success=success; result.errors=errors; result.verdict={"passed":success,"reason":"state","authority":"VERIFICATION_UNIT","requires_attestation":True}; return result
   artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=InconsistentSuccessCompiler())
   self.assertFalse(artifact.success); self.assertEqual(artifact.errors.count("CCG_COMPILER_RESULT_MALFORMED"),1)
   with self.assertRaisesRegex(ValueError,"CCG_COMPILE_REJECTED"): attest_artifact(artifact,verdict="ACCEPT",evidence="review",verifier_token="token",**attest_kwargs())
 def test_compile_success_with_errors_is_rejected(self):
  class InconsistentCompiler(Compiler):
   def compile_dialog(self,*args,**kwargs):
    result=super().compile_dialog(*args,**kwargs); result.errors=["E001 inconsistent result"]; result.verdict={"passed":False,"reason":"E001","authority":"VERIFICATION_UNIT"}; return result
  artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=InconsistentCompiler())
  self.assertFalse(artifact.success); self.assertTrue(artifact.errors)
  with self.assertRaisesRegex(ValueError,"CCG_COMPILE_REJECTED"): attest_artifact(artifact,verdict="ACCEPT",evidence="review",verifier_token="token",**attest_kwargs())
 def test_malformed_compiler_errors_fail_closed(self):
  for malformed in ("E001",[1],None):
   class MalformedErrorsCompiler(Compiler):
    def compile_dialog(self,*args,**kwargs):
     result=super().compile_dialog(*args,**kwargs); result.errors=malformed; return result
   artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=MalformedErrorsCompiler())
   self.assertFalse(artifact.success); self.assertIn("CCG_COMPILER_ERRORS_MALFORMED",artifact.errors)
   with self.assertRaisesRegex(ValueError,"CCG_COMPILE_REJECTED"): attest_artifact(artifact,verdict="ACCEPT",evidence="review",verifier_token="token",**attest_kwargs())
 def test_artifact_detaches_compiler_source_and_span_maps(self):
  class MutableCompiler(Compiler):
   def compile_dialog(self,*args,**kwargs):
    self.result=super().compile_dialog(*args,**kwargs); return self.result
  compiler=MutableCompiler(); artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=compiler); original_sha=artifact.artifact_sha
  compiler.result.sources["_src_kind"]="forged"; compiler.result.spans["condition_space.time_window"].append("late")
  self.assertEqual(artifact.artifact_sha,original_sha); self.assertEqual(artifact.source_kinds["_src_kind"],"rule"); self.assertEqual(artifact.spans["condition_space.time_window"],["span-time_window"])
 def test_malformed_compiler_result_fields_fail_closed(self):
  for field,value in (("lines",[]),("slots",[]),("slots",{"time_window":object()}),("sources",[]),("spans",{"condition_space.time_window":"bad"}),("warnings","warning")):
   class MalformedFieldCompiler(Compiler):
    def compile_dialog(self,*args,**kwargs):
     result=super().compile_dialog(*args,**kwargs); setattr(result,field,value); return result
   artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=MalformedFieldCompiler())
   self.assertFalse(artifact.success); self.assertEqual(artifact.errors.count("CCG_COMPILER_RESULT_MALFORMED"),1)
   with self.assertRaisesRegex(ValueError,"CCG_COMPILE_REJECTED"): attest_artifact(artifact,verdict="ACCEPT",evidence="review",verifier_token="token",**attest_kwargs())
 def test_unknown_compiler_source_kind_fails_closed(self):
  for source_kind in ("unknown","future-kind",None):
   class UnknownKindCompiler(Compiler):
    def compile_dialog(self,*args,**kwargs):
     result=super().compile_dialog(*args,**kwargs)
     if source_kind is None: result.sources.pop("_src_kind",None)
     else: result.sources["_src_kind"]=source_kind
     return result
   artifact=compile_artifact(DIALOG,{"node_id":"n1","revision":2},"compiler",source_principal="author",compiler=UnknownKindCompiler())
   self.assertFalse(artifact.success); self.assertEqual(artifact.errors.count("CCG_COMPILER_RESULT_MALFORMED"),1)
   with self.assertRaisesRegex(ValueError,"CCG_COMPILE_REJECTED"): attest_artifact(artifact,verdict="ACCEPT",evidence="review",verifier_token="token",**attest_kwargs())
 def test_compiler_and_source_identity_are_required(self):
  with self.assertRaisesRegex(ValueError,"CCG_SOURCE_PRINCIPAL_REQUIRED"): compile_artifact(DIALOG,"n","compiler",source_principal="",compiler=Compiler())
  with self.assertRaisesRegex(ValueError,"CCG_COMPILER_PORT_REQUIRED"): compile_artifact(DIALOG,{"node_id":"n","revision":1},"compiler",source_principal="author",compiler=object())
  with self.assertRaisesRegex(ValueError,"CCG_NODE_REF_REQUIRED"): compile_artifact(DIALOG,"n","compiler",source_principal="author",compiler=Compiler())
  with self.assertRaisesRegex(ValueError,"CCG_NODE_REF_NONCANONICAL"): compile_artifact(DIALOG,{"node_id":" n1 ","revision":2},"compiler",source_principal="author",compiler=Compiler())
  with self.assertRaisesRegex(ValueError,"CCG_TARGET_REVISION_REQUIRED"): compile_artifact(DIALOG,{"node_id":"n","revision":0},"compiler",source_principal="author",compiler=Compiler())
  calls=[]
  class CountingCompiler(Compiler):
   def compile_dialog(self,*args,**kwargs):
    calls.append(1); return super().compile_dialog(*args,**kwargs)
  with self.assertRaisesRegex(ValueError,"CCG_NODE_REF_MALFORMED"): compile_artifact(DIALOG,{"node_id":"n","revision":1,"extra":object()},"compiler",source_principal="author",compiler=CountingCompiler())
  self.assertEqual(calls,[])
 def test_credential_and_independent_verifier_required(self):
  a=make()
  with self.assertRaisesRegex(ValueError,"CCG_VERIFIER_CREDENTIAL_REQUIRED"): attest_artifact(a,verdict="ACCEPT",evidence="review",verifier_token="",**attest_kwargs())
  for who in ("author","compiler"):
   with self.assertRaisesRegex(ValueError,"CCG_VERIFIER_NOT_INDEPENDENT"): attest_artifact(a,verdict="ACCEPT",evidence="review",verifier_token="t",authenticate_verifier=lambda _,w=who:w,sign_attestation=sign)
 def test_defer_and_incomplete_compile_rejected(self):
  with self.assertRaisesRegex(ValueError,"CCG_ATTESTATION_NOT_ACCEPTED"): attest_artifact(make(),verdict="DEFER",evidence="pending",verifier_token="t",**attest_kwargs())
  a=make(); bad=type(a)(**{**a.__dict__,"success":False})
  with self.assertRaisesRegex(ValueError,"CCG_COMPILE_REJECTED"): attest_artifact(bad,verdict="ACCEPT",evidence="review",verifier_token="t",**attest_kwargs())
 def test_dry_run_no_write_apply_requires_cas_and_writer(self):
  a=make(); att=attest_artifact(a,verdict="ACCEPT",evidence="review",verifier_token="secret",**attest_kwargs()); calls=[]
  self.assertEqual(link_artifact(a,att)["outcome"],"dry_run_ready"); self.assertEqual(calls,[])
  self.assertEqual(link_artifact(a,att,apply=True)["outcome"],"revision_required")
  out=link_artifact(a,att,apply=True,expected_revision=2,caller_token="token",authenticate_writer=lambda _:"writer",write=lambda *a,**k:calls.append((a,k)) or {"commit_status":"committed","receipt":"receipt"},verify_attestation=verify,evidence="review")
  self.assertEqual(out["outcome"],"committed"); self.assertTrue(out["written"]); self.assertEqual(calls[0][1]["expected_revision"],2)
 def test_mutated_artifact_invalidates_attestation(self):
  a=make(); att=attest_artifact(a,verdict="ACCEPT",evidence="review",verifier_token="t",**attest_kwargs()); changed=type(a)(**{**a.__dict__,"source_sha":"0"*64}); self.assertEqual(link_artifact(changed,att)["outcome"],"attestation_binding_mismatch")
 def test_changed_target_revision_invalidates_attestation(self):
  artifact=make(); att=attest_artifact(artifact,verdict="ACCEPT",evidence="review",verifier_token="token",**attest_kwargs())
  changed=type(artifact)(**{**artifact.__dict__,"node_ref":{"node_id":"n1","revision":3}}); calls=[]
  out=link_artifact(changed,att,apply=True,expected_revision=3,caller_token="writer",authenticate_writer=lambda _: "writer",write=lambda *a,**k:calls.append(1) or {"commit_status":"committed"},verify_attestation=verify,evidence="review")
  self.assertEqual(out["outcome"],"attestation_binding_mismatch"); self.assertEqual(calls,[])
 def test_forged_signed_token_cannot_apply(self):
  a=make(); att=attest_artifact(a,verdict="ACCEPT",evidence="review",verifier_token="real-token",**attest_kwargs()); calls=[]
  forged=type(att)(**{**att.__dict__,"signed_token":"forged"})
  out=link_artifact(a,forged,apply=True,expected_revision=2,caller_token="writer",authenticate_writer=lambda _:"writer",write=lambda *a,**k:calls.append(1) or {"commit_status":"committed"},verify_attestation=verify,evidence="review")
  self.assertEqual(out["outcome"],"attestation_signature_invalid"); self.assertEqual(calls,[])
 def test_changed_evidence_prevents_apply(self):
  a=make(); att=attest_artifact(a,verdict="ACCEPT",evidence="review",verifier_token="secret",**attest_kwargs()); calls=[]
  out=link_artifact(a,att,apply=True,expected_revision=2,caller_token="writer",authenticate_writer=lambda _:"writer",write=lambda *a,**k:calls.append(1) or {"commit_status":"committed"},verify_attestation=verify,evidence="changed")
  self.assertEqual(out["outcome"],"attestation_evidence_mismatch"); self.assertEqual(calls,[])
if __name__=="__main__": unittest.main()
