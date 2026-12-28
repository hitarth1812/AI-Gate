export const billingConfig = {
  currency: "eur",
  retries: 3,
  apiKey: process.env.STRIPE_SECRET_KEY ?? "@@STRIPE@@",
};
