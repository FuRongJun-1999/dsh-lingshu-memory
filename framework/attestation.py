"""影子库和工作台共用的独立复核资格判断。"""


def verification_eligible(
    *,
    subject_revision,
    subject_sha,
    proof_revision,
    proof_sha,
    verifier_id,
    source_id,
    scope_covers,
    method_allowed,
    credential_exists,
    credential_time,
    verified_at,
):
    """功能名：复核版本、主体和凭据资格。
    适用条件：宿主已绑定身份与时钟，提交内容和证明可逐项比较。
    子功能：校验版本和摘要、拒绝自证、检查用途与凭据先后。
    不适用条件：不认证外部身份，不授予执行权限。
    """
    # Time values here are comparable integer instants in one trusted time domain.
    return (
        type(subject_revision) is int
        and subject_revision > 0
        and type(proof_revision) is int
        and subject_revision == proof_revision
        and type(subject_sha) is str
        and type(proof_sha) is str
        and bool(subject_sha)
        and subject_sha == proof_sha
        and type(verifier_id) is str
        and type(source_id) is str
        and bool(verifier_id)
        and bool(source_id)
        and verifier_id != source_id
        and scope_covers is True
        and method_allowed is True
        and credential_exists is True
        and type(credential_time) is int
        and type(verified_at) is int
        and credential_time < verified_at
    )
