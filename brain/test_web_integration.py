
"""
Test: Connect Tavily Web Search with Groq AI.
"""

from brain.web_search import WebSearch
from brain.ai_engine import AIEngine


def main():

    print("\nInitializing Sam's web integration...")

    # Initialize both services.
    search_engine = WebSearch()
    ai_engine = AIEngine()

    # Ask a question.
    question = "What are the latest developments in artificial intelligence?"

    print(f"\nYou: {question}")
    print("\nSam is searching the web...")

    # Get search results.
    results = search_engine.search(question)

    print("\nSam is checking the pages...")

    # Only sentences copied from the extracted pages can be returned.
    answer = ai_engine.generate_response(
        question,
        web_results=results
    )

    print("\n" + "=" * 45)
    print("SAM'S FINAL ANSWER")
    print("=" * 45)

    print(answer)


if __name__ == "__main__":
    main()
