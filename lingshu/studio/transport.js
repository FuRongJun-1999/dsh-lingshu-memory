const secret = document.querySelector('meta[name="lingshu-session"]').content;

/** 功能名：提交本机页面请求。适用条件：当前服务注入独立会话标记。
 * 子功能：同源提交一次，支持取消后台查询并保留错误码。不适用条件：代替账户权限核对或自动重试写入。 */
export async function sessionPost(body, errors = {}, signal) {
  const response = await fetch('/api', {
    method: 'POST',
    signal,
    headers: { 'X-Lingshu': secret, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const out = await response.json();
  if (!response.ok) {
    const x = new Error(errors[out.error] || '未能完成操作，请核对输入和当前版本');
    x.code = out.error;
    throw x;
  }
  return out;
}
