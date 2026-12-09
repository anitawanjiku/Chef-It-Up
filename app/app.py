from flask import Flask, render_template, jsonify, abort, request, session, redirect, url_for
import json
import random
import sqlite3
import csv

app = Flask(__name__, static_folder="../www/static")
app.secret_key = "change-me"

#region 404
# inbuilt function which takes error as parameter
@app.errorhandler(404) 
def not_found(e):
    # defining function
    return render_template("404.html") 
#endregion

#region Template
@app.route("/template")
def home():
    return render_template("template.html")
#endregion

#region Meals
@app.route("/meals")
def get_meals():
    '''
    This is the meal from the home page bottom. We changed it from the json and it is faster.
    '''
    #initialize db
    ciu = sqlite3.connect('data/chefItUp.db')
    cursor = ciu.cursor()
    
    #query to execute
    cursor.execute("""SELECT recipe_id, name, minutes FROM recipe_info ORDER BY random() LIMIT 3""")

    #select id, name, and minutes to webpage
    rec_info = []
    for row in cursor.fetchall():
        rec_info.append({
            "id": row[0], "name": row[1], "minutes": row[2],
        })

    ciu.close()

    return jsonify(rec_info) 
#endregion

#region Ingredients
@app.route("/ingredient")
def random_ingredient():
    '''
    This is the ingredient from the home page bottom. We changed it from the json and it is faster.
    '''
    #initialize db
    ciu = sqlite3.connect('data/chefItUp.db')
    cursor = ciu.cursor()
    
    #query to execute
    cursor.execute("""select ingredient from ingredients order by random() limit 1""")

    results = cursor.fetchall()

    ciu.commit()
    ciu.close()

    return jsonify({"ingredient": results})
#endregion
 
# Number of results to display per page
per_page = 10

#region All Recipes
@app.route("/allrecipes")
def all_recipes():
    #filter_by = request.args.get("filter-by", "name")
    #is_vegetarian = request.args.get("vegetarian")
    #is_vegan = request.args.get("vegan")

    # Get the search text from the search bar
    #search_bar = request.args.get("search-bar", "").strip()

    # Get page number from URL, default to 1
    page= max(request.args.get("page", 1, type=int), 1)

    # Skip the results from earlier pages (page 2 skips 10, page 3 skips 20)
    offset = (page - 1) * per_page

    # Connect to the database
    ciu = sqlite3.connect('data/chefItUp.db')
    cursor = ciu.cursor()

    # Query to execute name
    query = """SELECT recipe_id, name, minutes, description FROM recipe_info ORDER BY recipe_id LIMIT ? OFFSET ?;"""
    
    cursor.execute(query, (per_page + 1, offset))
    rows = cursor.fetchall()

    # If an 11th row came back, there's another page; only show the first 10
    has_next = len(rows) > per_page
    rows = rows[:per_page]

    # Turn each row into a dict so the template can use names like recipe["name"]
    results_lst = []
    for row in rows:
        rec_info = {
            "id" : row[0], "name" : row[1], "minutes" : row[2], "description" : row[3],
            }
        results_lst.append(rec_info)

    ciu.close()

    # Show the results page; "id" is used to link each result to its recipe page
    return render_template('allrecipes.html', results=results_lst, page=page, has_next=has_next)
#endregion

#region Search
# Filters are save in each search session so each new one builds on what is previously searched

'''
Each filter type maps to one SQL condition.
So filters can be combined with AND.
'''
CONDITIONS = {
    "name": "name LIKE '%' || ? || '%'",
    "ingredients": """EXISTS (
        SELECT 1 FROM recipe_ingredients ri
        JOIN ingredients ing ON ri.ingredient_id = ing.ingredient_id
        WHERE ri.recipe_id = recipe_info.recipe_id
          AND ing.ingredient LIKE '%' || ? || '%')""",
    # CAST makes sure minutes are compared as numbers, not text
    "minutes": "CAST(minutes AS INTEGER) <= ?",
    # Typed tag search: partial match, so "veg" finds "vegetarian"
    "tags": """EXISTS (
        SELECT 1 FROM recipe_tags rt
        WHERE rt.recipe_id = recipe_info.recipe_id
          AND rt.tag LIKE '%' || ? || '%')""",
    # Clicked tag on a recipe page: exact match
    "tag": """EXISTS (
        SELECT 1 FROM recipe_tags rt
        WHERE rt.recipe_id = recipe_info.recipe_id
          AND rt.tag = ?)""",
    # Meal type and diet come from the filter panel, exact match
    "meal_type": """EXISTS (
        SELECT 1 FROM recipe_tags rt
        WHERE rt.recipe_id = recipe_info.recipe_id
          AND rt.tag = ?)""",
    "diet": """EXISTS (
        SELECT 1 FROM recipe_tags rt
        WHERE rt.recipe_id = recipe_info.recipe_id
          AND rt.tag = ?)""",
}

def append_filter(filters, filter_type, value):
    '''
    This adds one filter to the list if it's valid and not already there.
    '''
    value = str(value).strip()

    # We skip unknown filter types and empty values (like "Any" or a blank box)
    if filter_type not in CONDITIONS or not value:
        return

    # We check for minutes to be a whole number
    if filter_type == "minutes":
        if not value.isdigit():
            return
        value = int(value)

    # This avoids duplicate filters
    new_filter = {"type": filter_type, "value": value}
    if new_filter not in filters:
        filters.append(new_filter)


def filters_to_args(filters):
    '''
    This turns the list of filters back into URL parameters so we can build links,
    e.g. {"ingredients": ["beef"], "minutes": [60]}
    '''
    args = {}
    for f in filters:
        args.setdefault(f["type"], []).append(f["value"])
    return args


@app.route("/search", methods=["GET"])
def search():
    '''
    This is the search page. Every filter the user picks is kept in the URL,
    so each new filter builds on the previous search.
    '''
    # Get every filter from the URL, e.g. ?ingredients=beef&minutes=60&diet=vegan
    filters = []
    for key in CONDITIONS:
        for value in request.args.getlist(key):
            append_filter(filters, key, value)

    # The search bar sends one new filter as filter-by + search-bar.
    # We add it to the others and redirect so the URL lists every filter by name.
    new_type = request.args.get("filter-by")
    if new_type:
        append_filter(filters, new_type, request.args.get("search-bar", ""))
        return redirect(url_for("search", **filters_to_args(filters)))

    # We start with WHERE 1=1 (always true) so every filter can be added with AND
    where = " WHERE 1=1"
    params = []
    for f in filters:
        where += " AND " + CONDITIONS[f["type"]]
        params.append(f["value"])

    # Connect to the database
    ciu = sqlite3.connect('data/chefItUp.db')
    cursor = ciu.cursor()

    # Count every matching recipe so we can show the total number of pages
    cursor.execute("SELECT COUNT(*) FROM recipe_info" + where, params)
    total = cursor.fetchone()[0]
    total_pages = max(1, (total + per_page - 1) // per_page)

    # Get page number from URL, kept between 1 and the last page
    page = request.args.get("page", 1, type=int)
    page = min(max(page, 1), total_pages)

    # Skip the results from earlier pages (page 2 skips 10, page 3 skips 20)
    offset = (page - 1) * per_page

    # Query to execute: only this page's recipes
    cursor.execute("SELECT recipe_id, name, minutes, description FROM recipe_info" + where +
                   " ORDER BY recipe_id LIMIT ? OFFSET ?;", params + [per_page, offset])
    rows = cursor.fetchall()

    ciu.close()

    # Turn each row into a dict so the template can use names like recipe["name"]
    results_lst = []
    for row in rows:
        results_lst.append({"id": row[0], "name": row[1], "minutes": row[2], "description": row[3]})

    # Build the links that keep the current filters: one to remove each filter, plus Previous/Next
    args = filters_to_args(filters)
    for i, f in enumerate(filters):
        f["remove_url"] = url_for("search", **filters_to_args(filters[:i] + filters[i + 1:]))
    prev_url = url_for("search", page=page - 1, **args)
    next_url = url_for("search", page=page + 1, **args)

    # Show the results page; "current" lets the filter panel show what's already applied
    return render_template('search.html', results=results_lst, filters=filters, current=args,
                           page=page, total_pages=total_pages, has_next=page < total_pages,
                           prev_url=prev_url, next_url=next_url)
                           
#endregion

#region Recipe
@app.route("/recipe/<int:recipe_index>")
def recipe(recipe_index):
    ciu = sqlite3.connect('data/chefItUp.db')
    cursor = ciu.cursor()

    #Get name, description, minutes, n_stps, and n_ingredients
    cursor.execute("""SELECT name, description, minutes, n_steps, n_ingredients 
                      FROM recipe_info WHERE recipe_id = ?""", (recipe_index,))
    main_info = cursor.fetchone()

    #if a recipe doesn't come back, 404 error
    if main_info is None:
        ciu.close()
        abort(404)

    #get ingredients and put them into a list
    cursor.execute("""SELECT ingredient FROM ingredients AS ing 
                      JOIN recipe_ingredients AS recing 
                      ON ing.ingredient_id = recing.ingredient_id 
                      WHERE recing.recipe_id = ?""", (recipe_index,))
    ingred_lst = [row[0] for row in cursor.fetchall()]

    #get steps and put them into a list
    cursor.execute("""SELECT step_text FROM steps 
                      WHERE recipe_id = ? ORDER BY step_number""", (recipe_index,))
    step_lst = [row[0] for row in cursor.fetchall()]

    #get nutrition and put it into a list
    cursor.execute("""SELECT calories, total_fat, sugar, sodium, protein, 
                      saturated_fat, carbohydrates 
                      FROM nutrition WHERE recipe_id = ?""", (recipe_index,))
    nutrit = cursor.fetchone()

    #get tags and put them into a list
    cursor.execute("""SELECT tag FROM recipe_tags
                   WHERE recipe_id = ?""", (recipe_index,))
    tag_lst = [row[0] for row in cursor.fetchall()]

    ciu.close()

    recipe_data = {
        "name": main_info[0],
        "description": main_info[1],
        "minutes": main_info[2],
        "n_steps": main_info[3],
        "n_ingredients": main_info[4],
        "ingredients": ingred_lst,
        "steps": step_lst,
        "nutrition": list(nutrit) if nutrit else [],
        "tags": tag_lst
    }

    return render_template(
        "recipe.html", recipe=recipe_data, recipe_index=recipe_index
    )
#endregion

#region Review
@app.route("/review", methods=["POST"])
def review_entry():
    recipe_index = request.form.get("recipe_index", type=int)
    reviewer_name = request.form.get("name", "").strip()
    review_text = request.form.get("review", "").strip()
    rating = request.form.get("rating", type=int)

    if recipe_index is None:
        return jsonify({"error": "A recipe is required."}), 400
    if not reviewer_name or not review_text:
        return jsonify({"error": "Name and review are required."}), 400
    if rating is None or not 1 <= rating <= 5:
        return jsonify({"error": "Rating must be between 1 and 5."}), 400

    ciu = sqlite3.connect('data/chefItUp.db')
    try:
        cursor = ciu.cursor()
        cursor.execute(
            "SELECT 1 FROM recipe_info WHERE recipe_id = ?", (recipe_index,)
        )
        if cursor.fetchone() is None:
            return jsonify({"error": "Recipe not found."}), 404

        cursor.execute(
            """INSERT INTO reviews
               (recipe_id, review_text, rating, reviewer_name, review_parent)
               VALUES (?, ?, ?, ?, 0)""",
            (recipe_index, review_text, rating, reviewer_name),
        )
        ciu.commit()
    finally:
        ciu.close()

    return jsonify({"status": "submitted"}), 201

@app.route("/reviews/<int:recipe_index>")
def get_reviews(recipe_index):
    ciu = sqlite3.connect('data/chefItUp.db')
    try:
        cursor = ciu.cursor()
        ciu.commit()
        cursor.execute(
            "SELECT 1 FROM recipe_info WHERE recipe_id = ?", (recipe_index,)
        )
        if cursor.fetchone() is None:
            return jsonify({"error": "Recipe not found."}), 404

        cursor.execute(
            """SELECT reviewer_name, review_text, rating
               FROM reviews WHERE recipe_id = ? ORDER BY rowid DESC""",
            (recipe_index,),
        )
        reviews = [
            {"name": row[0], "review": row[1], "rating": row[2]}
            for row in cursor.fetchall()
        ]
    finally:
        ciu.close()

    return jsonify(reviews)
#endregion

#region Contact
@app.route("/contact", methods=["POST"])
def contact():
    ''' 
    This is for saving the messages from contact forms
    '''

    data = request.get_json()

    # add the message to the CSV file
    with open("data/contact_messages.csv", "a", newline="") as f:
        csv.writer(f).writerow([data["fname"], data["lname"], data["feedback"]])
    return jsonify({"status": "submitted"})
#endregion