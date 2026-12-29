export function Note({ text }: { text: string }) {
  return <p dangerouslySetInnerHTML={{ __html: text }} />;
}
