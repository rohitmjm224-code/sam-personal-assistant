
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

    # Convert search results into text.
    web_context = ""

    for result in results:

        web_context += (
            f"\nTitle: {result.get('title', '')}\n"
            f"URL: {result.get('url', '')}\n"
            f"Content: {result.get('content', '')}\n"
        )

    if not web_context:
        print("Sam could not find any search results.")
        return

    print("\nSam is reading the search results...")
    print("\nSam is preparing an answer...")

    # Ask Groq to answer using the search results.
    answer = ai_engine.generate_response(
        question,
        web_context=web_context
    )

    print("\n" + "=" * 45)
    print("SAM'S FINAL ANSWER")
    print("=" * 45)

    print(answer)


if __name__ == "__main__":
    main()
