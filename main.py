import asyncio
import re
from typing import List, Optional
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(
    title="Calendly Link Finder",
    description="Find valid Calendly links for a given person's name",
    version="1.0.0"
)


class CalendlyCheck(BaseModel):
    """Model for individual Calendly URL check result"""
    username: str = Field(..., description="The username that was checked")
    url: str = Field(..., description="The full Calendly URL that was checked")
    exists: bool = Field(..., description="Whether the Calendly page exists")


# Removed FindCalendlyRequest as we're using path parameters now


class FindCalendlyResponse(BaseModel):
    """Response model for Calendly link search results"""
    input_name: str = Field(..., description="The original input name")
    checked_urls: List[CalendlyCheck] = Field(..., description="List of all checked URLs and their existence status")


def generate_username_variations(name: str) -> List[str]:
    """
    Generate various username variations from a full name.
    Returns at least 20 plausible Calendly usernames.
    """
    # Clean and split the name
    name = name.strip()
    parts = re.split(r'\s+', name.lower())
    
    if len(parts) < 2:
        # If only one name part, return variations of just that
        single_name = parts[0] if parts else name.lower()
        return [
            single_name,
            single_name.replace(' ', ''),
            single_name.replace(' ', '.'),
            single_name.replace(' ', '-'),
            single_name.replace(' ', '_'),
        ]
    
    first_name = parts[0]
    last_name = parts[-1]
    middle_names = parts[1:-1] if len(parts) > 2 else []
    
    # Get initials
    first_initial = first_name[0] if first_name else ''
    last_initial = last_name[0] if last_name else ''
    middle_initials = ''.join([name[0] for name in middle_names]) if middle_names else ''
    
    # Generate variations
    variations = set()
    
    # Basic combinations
    variations.add(f"{first_name}{last_name}")
    variations.add(f"{first_name}.{last_name}")
    variations.add(f"{first_name}-{last_name}")
    variations.add(f"{first_name}_{last_name}")
    
    # With middle names
    if middle_names:
        full_middle = ''.join(middle_names)
        variations.add(f"{first_name}{full_middle}{last_name}")
        variations.add(f"{first_name}.{full_middle}.{last_name}")
        variations.add(f"{first_name}-{full_middle}-{last_name}")
        variations.add(f"{first_name}_{full_middle}_{last_name}")
    
    # Initial combinations
    variations.add(f"{first_initial}{last_name}")
    variations.add(f"{first_initial}.{last_name}")
    variations.add(f"{first_initial}-{last_name}")
    variations.add(f"{first_initial}_{last_name}")
    
    variations.add(f"{first_name}{last_initial}")
    variations.add(f"{first_name}.{last_initial}")
    variations.add(f"{first_name}-{last_initial}")
    variations.add(f"{first_name}_{last_initial}")
    
    # Just initials
    if first_initial and last_initial:
        variations.add(f"{first_initial}{last_initial}")
        variations.add(f"{first_initial}.{last_initial}")
        variations.add(f"{first_initial}-{last_initial}")
        variations.add(f"{first_initial}_{last_initial}")
    
    # With middle initials
    if middle_initials:
        variations.add(f"{first_initial}{middle_initials}{last_initial}")
        variations.add(f"{first_initial}.{middle_initials}.{last_initial}")
        variations.add(f"{first_initial}-{middle_initials}-{last_initial}")
        variations.add(f"{first_initial}_{middle_initials}_{last_initial}")
    
    # Short forms
    if len(first_name) > 1 and len(last_name) > 1:
        variations.add(f"{first_name[:2]}{last_name}")
        variations.add(f"{first_name[:2]}.{last_name}")
        variations.add(f"{first_name[:2]}-{last_name}")
        variations.add(f"{first_name[:2]}_{last_name}")
        
        variations.add(f"{first_name}{last_name[:2]}")
        variations.add(f"{first_name}.{last_name[:2]}")
        variations.add(f"{first_name}-{last_name[:2]}")
        variations.add(f"{first_name}_{last_name[:2]}")
    
    # Title case variations
    title_first = first_name.title()
    title_last = last_name.title()
    variations.add(f"{title_first}{title_last}")
    variations.add(f"{title_first}.{title_last}")
    variations.add(f"{title_first}-{title_last}")
    variations.add(f"{title_first}_{title_last}")
    
    # Additional creative variations
    variations.add(f"{first_name[0]}{last_name}")
    variations.add(f"{first_name[0]}.{last_name}")
    variations.add(f"{first_name[0]}-{last_name}")
    variations.add(f"{first_name[0]}_{last_name}")
    
    # Remove empty strings and ensure we have at least 20 variations
    variations = {v for v in variations if v and len(v) > 0}
    
    # If we don't have enough variations, add some more creative ones
    if len(variations) < 20:
        # Add some number variations
        for i in range(1, 6):
            variations.add(f"{first_name}{last_name}{i}")
            variations.add(f"{first_name}.{last_name}{i}")
            variations.add(f"{first_name}-{last_name}{i}")
            variations.add(f"{first_name}_{last_name}{i}")
    
    # Convert to list and sort for consistent output
    return sorted(list(variations))[:25]  # Return up to 25 variations


async def check_calendly_url_exists(url: str, client: httpx.AsyncClient) -> bool:
    """
    Check if a Calendly URL exists by making an HTTP request.
    Returns True if the page exists and contains 'Calendly', False otherwise.
    """
    try:
        # Try HEAD request first (more efficient)
        response = await client.head(url, timeout=10.0, follow_redirects=True)
        
        # If HEAD is not allowed, try GET
        if response.status_code == 405:
            response = await client.get(url, timeout=10.0, follow_redirects=True)
        
        # Check if status is 200 and content contains 'Calendly'
        if response.status_code == 200:
            # For HEAD requests, we can't check content, so assume it exists
            if response.request.method == "HEAD":
                return True
            
            # For GET requests, check if content contains 'Calendly'
            content = response.text.lower()
            return 'calendly' in content
        
        return False
        
    except (httpx.TimeoutException, httpx.ConnectError, httpx.HTTPError):
        return False
    except Exception:
        return False


@app.get("/find_calendly/{first_name}/{last_name}", response_model=FindCalendlyResponse)
async def find_calendly(first_name: str, last_name: str) -> FindCalendlyResponse:
    """
    Find valid Calendly links for a given person's first and last name.
    
    This endpoint generates various username variations from the input names
    and checks if corresponding Calendly URLs exist.
    
    Args:
        first_name: The person's first name
        last_name: The person's last name
    """
    try:
        # Combine first and last name
        full_name = f"{first_name} {last_name}"
        
        # Generate username variations
        usernames = generate_username_variations(full_name)
        
        if not usernames:
            raise HTTPException(
                status_code=400, 
                detail="Could not generate valid usernames from the provided names"
            )
        
        # Create HTTP client
        async with httpx.AsyncClient() as client:
            # Check all URLs concurrently
            tasks = []
            for username in usernames:
                url = f"https://calendly.com/{quote(username)}"
                task = check_calendly_url_exists(url, client)
                tasks.append((username, url, task))
            
            # Wait for all checks to complete
            results = []
            for username, url, task in tasks:
                exists = await task
                results.append(CalendlyCheck(
                    username=username,
                    url=url,
                    exists=exists
                ))
        
        return FindCalendlyResponse(
            input_name=full_name,
            checked_urls=results
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Internal server error: {str(e)}"
        )


@app.get("/")
async def root():
    """Health check endpoint"""
    return {"message": "Calendly Link Finder API is running"}


@app.get("/health")
async def health_check():
    """Health check endpoint for monitoring"""
    return {"status": "healthy", "service": "calendly-finder"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
