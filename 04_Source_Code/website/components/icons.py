"""One icon for each idea, used the same way on every page (Material Symbols, the icon font of Streamlit).

A heading, a tab, a folded box or a line of a list finds its icon here by its own words, so the same words always get the
same icon. Similar ideas share one: a basket is always a basket, money is always a banknote, a test is always a checklist.
"""

BASKET, BOUGHT, CLOTHES, PEOPLE, NEW, KNOWN = "shopping_basket", "receipt_long", "checkroom", "groups", "person_add", "how_to_reg"
MONEY, TIME, DATE, SHOP, PHOTO = "payments", "schedule", "calendar_month", "storefront", "image"
DATA, CLEAN, LAYERS, TABLE, FOLDER = "database", "cleaning_services", "layers", "table_view", "folder"
RULE, TEST, TUNE, TASTE, BEST = "link", "fact_check", "tune", "favorite", "trophy"
FAST, GROW, WORKER, COMPUTER, AGAIN = "bolt", "trending_up", "memory", "computer", "autorenew"
WHY, LIMIT, REJECTED, MATHS, PATH = "help", "warning", "block", "calculate", "account_tree"
ANSWER, WORDS, CHART, LEARN = "lightbulb", "dictionary", "bar_chart", "school"

ICONS = {
    # Home
    "Start with a type": CLOTHES, "Outfits shoppers put together": BASKET, "Do the suggestions work?": TEST,
    "Should each group of customers get its own suggestions?": PEOPLE, "How it works": PATH,
    "Customers we know": KNOWN, "New customers": NEW, "Marketing": "campaign",
    # Try the model
    "Get suggestions": CLOTHES, "Check two pieces": "compare_arrows", "1. Choose a piece": CLOTHES, "2. To wear with it": BASKET,
    "You may also like": "recommend", "2. You may also like": "recommend", "2. The shop suggests": "recommend",
    "Do these two go together?": "compare_arrows", "How did it choose?": WHY, "The same pair in each customer group": PEOPLE,
    # The data
    "The files": FOLDER, "Cleaning": CLEAN, "Photos": PHOTO, "Storage": LAYERS, "Limits": LIMIT,
    "Why this dataset?": WHY, "Learning and testing": LEARN, "Before and after": CLEAN, "What was checked": "checklist",
    "Where values are missing": "search_off", "Every photo was opened and checked": PHOTO, "Four layers in Delta Lake": LAYERS,
    "Safety checks": "shield", "What the data cannot tell us": LIMIT,
    "It needs big data tools": WORKER, "It has real baskets": BASKET, "Customers come back": AGAIN, "It is a real shop problem": SHOP,
    "Bronze": "file_copy", "Silver": CLEAN, "Quarantine": REJECTED, "Gold": TABLE,
    "Prices are scaled": MONEY, "Only the day is known": DATE, "Customers are anonymous": "person_off",
    "New customers are simulated": NEW, "One machine": COMPUTER,
    # What sells
    "When": DATE, "What": CLOTHES, "Baskets": BASKET, "Shoppers": PEOPLE, "Statistics": CHART,
    "Baskets each month": BASKET, "Money spent each month": MONEY, "Days of the week": DATE, "Best-selling clothes": BEST,
    "By section": SHOP, "By type of clothes": CLOTHES, "Best sellers in a list": BEST, "How many articles are in a basket?": BASKET,
    "Store or online": SHOP, "How long until they come back?": TIME, "Customers by age": PEOPLE, "Spend per basket by age": MONEY,
    "From one visit to regulars": AGAIN, "Descriptive statistics": MATHS, "Which features move together?": "scatter_plot",
    # Customer groups
    "By value (RFM)": MONEY, "By taste": TASTE, "How many groups?": TUNE, "The rule": TUNE,
    # Bought together
    "Look through the rules": RULE, "How the rules were made": PATH, "See these rules as charts": CHART, "Rules found in each group": PEOPLE,
    # Results
    "The result": CHART, "How it was tested": TEST, "All the numbers": TABLE, "The four methods": RULE,
    "One article is hidden, the rules guess it": "visibility_off", "Why these measures?": WHY, "Choosing the settings": TUNE,
    "Every measure": TABLE, "Rule quality on the training baskets": RULE, "What each method costs": TIME,
    "Each group on its own customers": PEOPLE, "Learn": LEARN, "Choose settings": TUNE, "Learn again": AGAIN, "Test once": TEST,
    "Hit@5": "target", "Precision, recall and F1": MATHS, "Coverage": "pie_chart", "Support, confidence and lift": RULE,
    # Spark speed
    "A faster query": FAST, "More data, more workers": GROW, "One query, four ways": TIME, "What made it faster": FAST,
    "What Spark really did": PATH, "Time as the data grows": GROW, "Every run": TABLE,
    "Clean tables": CLEAN, "Fewer folders": FOLDER, "Fewer columns": "view_column", "A smarter join": "merge", "Plans that adapt": PATH,
    # About the project
    "The idea": "flag", "Earlier research": LEARN, "Tools": "build", "What we learned": ANSWER, "References": "menu_book",
    "The problem": WHY, "What we set out to do": "flag", "Why it is useful": "recommend", "What other studies did": LEARN,
    "The gap": "search_off", "What we used, and why": "build", "The short answer": ANSWER, "What worked well": "check_circle",
    "What did not": "cancel", "What we would do next": "next_plan",
    "Prepare the data": CLEAN, "Group the customers": PEOPLE, "Find the rules": RULE, "Test them fairly": TEST, "Measure Spark": "speed",
    "Rules beat best sellers": BEST, "New customers are covered": NEW, "Spark became much faster": FAST, "More workers helped": WORKER,
    "Value groups": MONEY, "Baskets without a suggestion": BASKET, "One computer": COMPUTER, "No season": DATE,
    "Use the photos": PHOTO, "Add the season": DATE, "Use a real cluster": "dns", "Suggest live": "sensors",
    # On many pages
    "What the words on this page mean": WORDS,
}


def material(name: str) -> str:
    """The icon of some words as Streamlit writes it, e.g. ':material/groups:'."""
    return f":material/{ICONS[name]}:"
