from typing import List, Tuple, Dict
import numpy as np
from gaps.progress_bar import print_progress


class ImageAnalysis(object):
    """Cache for dissimilarity measures of individuals

    Class have static lookup table where keys are Piece's id's.  For each pair
    puzzle pieces there is a map with values representing dissimilarity measure
    between them. Each next generation have greater chance to use cached value
    instead of calculating measure again.

    Attributes:
        dissimilarity_measures: Dictionary with cached dissimilarity measures for pieces
        best_match_table: Dictionary with best matching piece for each edge and piece

    """

    dissimilarity_measures: Dict[Tuple, Dict[str, float]] = {}
    best_match_table: Dict[int, Dict[str, List[Tuple[int, float]]]] = {}

    @classmethod
    def analyze_image(cls, pieces):
        cls.dissimilarity_measures.clear()
        cls.best_match_table.clear()
        if not pieces:
            return
        for piece in pieces:
            cls.best_match_table[piece.id] = {"T": [], "R": [], "D": [], "L": []}

        # Cache the four strips once. Compare one outgoing edge to a batch
        # of incoming edges while preserving the per-pixel reduction order.
        edges = {
            "LR": (np.stack([p[:, -1, :] for p in pieces]), np.stack([p[:, 0, :] for p in pieces])),
            "TD": (np.stack([p[-1, :, :] for p in pieces]), np.stack([p[0, :, :] for p in pieces])),
        }
        for first, piece in enumerate(pieces):
            print_progress(first + 1, len(pieces), prefix="=== Analyzing image:")
            for orientation, (outgoing, incoming) in edges.items():
                batch = max(1, 262144 // incoming[0].size)
                for start in range(0, len(pieces), batch):
                    delta = outgoing[first] - incoming[start:start + batch]
                    squared = np.power(delta / 255.0, 2)
                    measures = np.sqrt(squared.sum(axis=2).sum(axis=1))
                    for second, measure in enumerate(measures, start):
                        if first == second:
                            continue
                        other = pieces[second].id
                        cls.put_dissimilarity((piece.id, other), orientation, measure)
                        cls.best_match_table[other][orientation[0]].append((piece.id, measure))
                        cls.best_match_table[piece.id][orientation[1]].append((other, measure))

        for piece in pieces:
            for matches in cls.best_match_table[piece.id].values():
                matches.sort(key=lambda pair: pair[1])

    @classmethod
    def put_dissimilarity(cls, ids, orientation, value):
        """Puts a new value in lookup table for given pieces

        :params ids:         Identfiers of puzzle pieces
        :params orientation: Orientation of puzzle pieces. Possible values are:
                             'LR' => 'Left-Right'
                             'TD' => 'Top-Down'
        :params value:       Value of dissimilarity measure

        Usage::

            >>> from gaps.image_analysis import ImageAnalysis
            >>> ImageAnalysis.put_dissimilarity([1, 2], "TD", 42)
        """
        if ids not in cls.dissimilarity_measures:
            cls.dissimilarity_measures[ids] = {}
        cls.dissimilarity_measures[ids][orientation] = value

    @classmethod
    def get_dissimilarity(cls, ids, orientation):
        """Returns previously cached dissimilarity measure for input pieces

        :params ids:         Identfiers of puzzle pieces
        :params orientation: Orientation of puzzle pieces. Possible values are:
                             'LR' => 'Left-Right'
                             'TD' => 'Top-Down'

        Usage::

            >>> from gaps.image_analysis import ImageAnalysis
            >>> ImageAnalysis.get_dissimilarity([1, 2], "TD")

        """
        return cls.dissimilarity_measures[ids][orientation]

    @classmethod
    def best_match(cls, piece, orientation):
        """ "Returns best match piece for given piece and orientation"""
        return cls.best_match_table[piece][orientation][0][0]
