def load_order_totals(users, order_model):
    totals = []
    for user in users:
        # Deliberate static N+1 fixture pattern: a query inside a loop.
        totals.append(order_model.objects.filter(user_id=user.id).count())
    return totals
