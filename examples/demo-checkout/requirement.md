The checkout service charges a customer once per order through the payment
provider and marks the order paid. Clients retry a checkout request when they
receive a 5xx response. The provider can time out after it has already
charged the card, and webhooks can arrive late, twice, or not at all. A
customer must never be charged twice for the same order.
