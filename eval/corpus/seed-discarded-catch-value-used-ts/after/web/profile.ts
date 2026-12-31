import { loadProfile } from "./api";

export async function greeting(id: string): Promise<string> {
  const profile = await loadProfile(id).catch(() => {});
  return profile ? `Hello ${profile.name}` : "Hello";
}
