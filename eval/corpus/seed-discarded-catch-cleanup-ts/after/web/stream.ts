export async function firstChunk(body: ReadableStream<string>): Promise<string> {
  const reader = body.getReader();
  const { value } = await reader.read();
  await reader.cancel().catch(() => {});
  return value ?? "";
}
