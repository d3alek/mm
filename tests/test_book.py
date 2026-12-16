import unittest

from book import source, translate


class Roles(unittest.TestCase):
    def test_headed_recipe(self):
        rs = source.roles([
            ("p", "These rolls are fresh."),
            ("p", "Sprouts help the brain."),
            ("p", "Spring Rolls"),
            ("p", "Ingredients:"),
            ("li", "6 rice papers"),
            ("p", "Dipping sauce (optional):"),
            ("li", "3 tbsps lime juice"),
            ("p", "Directions:"),
            ("p", "Soak the rice papers."),
            ("p", "Serves 2-3"),
            ("p", "Get over 80 more delicious recipes and learn how to heal in Life-Changing Foods."),
            ("p", "Categories: Appetizers, New Recipes"),
        ], "Spring Rolls")
        self.assertEqual(rs, [
            ("intro", "These rolls are fresh."),
            ("intro", "Sprouts help the brain."),
            ("ing_head", ""),
            ("ing", "6 rice papers"),
            ("sub", "Dipping sauce (optional):"),
            ("ing", "3 tbsps lime juice"),
            ("dir_head", ""),
            ("step", "Soak the rice papers."),
            ("note", "Serves 2-3"),
        ])

    def test_two_recipes_in_one_post(self):
        rs = source.roles([
            ("p", "Ingredients:"), ("li", "1 potato"), ("p", "Directions:"), ("p", "Bake the potato."),
            ("p", "Garlic Dip"),
            ("p", "Ingredients:"), ("li", "1 garlic clove"), ("p", "Directions:"), ("p", "Blend."),
        ], "Potatoes")
        self.assertIn(("sub", "Garlic Dip"), rs)
        self.assertEqual([r for r, _ in rs].count("ing_head"), 2)

    def test_post_without_headings(self):
        rs = source.roles([
            ("p", "A simple tea."), ("li", "1 cup water"), ("li", "1 lemon"), ("p", "Squeeze the lemon into the water."),
        ], "Lemon Water")
        self.assertEqual([r for r, _ in rs], ["intro", "ing_head", "ing", "ing", "dir_head", "step"])


class Chapters(unittest.TestCase):
    def test_first_matching_chapter_wins(self):
        self.assertEqual(source.chapter_of(["Diet › Raw", "Breakfast › Smoothies"]), "smoothies")
        self.assertEqual(source.chapter_of(["Courses › Desserts", "Holiday Recipes › Christmas"]), "desserts")
        self.assertIsNone(source.chapter_of(["New Recipes"]))


class Batches(unittest.TestCase):
    def test_batches_split_by_words(self):
        r = lambda i: {"id": str(i), "title": "T", "roles": [("intro", "word " * 1000)]}
        self.assertEqual([len(b) for b in translate.batches([r(i) for i in range(5)], words=2500)], [2, 2, 1])

    def test_last_json_array(self):
        self.assertEqual(translate.last_json_array('Here: [{"id": "a"}]'), [{"id": "a"}])


if __name__ == "__main__":
    unittest.main()
