import os
from typing import List
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import httpx
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="Calendly Integration")

CALENDLY_TOKEN = os.getenv("CALENDLY_TOKEN")
BASE_URL = "https://api.calendly.com"
HEADERS = {
    "Authorization": f"Bearer {CALENDLY_TOKEN}",
    "Content-Type": "application/json"
}

class EventType(BaseModel):
    name: str
    uri: str
    scheduling_url: str
    duration: int


class BookingRequest(BaseModel):
    event_type_uri: str
    invitee_name: str
    invitee_email: str


class BookingResponse(BaseModel):
    booking_url: str
    message: str


async def get_current_user_uri(client: httpx.AsyncClient) -> str:
    response = await client.get(f"{BASE_URL}/users/me", headers=HEADERS)
    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid Calendly Token")
    return response.json()["resource"]["uri"]

@app.get("/event-types", response_model=List[EventType])
async def list_event_types():
    async with httpx.AsyncClient() as client:
        user_uri = await get_current_user_uri(client)

        response = await client.get(
            f"{BASE_URL}/event_types",
            params={"user": user_uri},
            headers=HEADERS
        )

        if response.status_code != 200:
            raise HTTPException(status_code=400, detail="Failed to fetch event types")

        events = []
        for item in response.json().get("collection", []):
            if item.get("active"):  # Only show active events
                events.append({
                    "name": item["name"],
                    "uri": item["uri"],
                    "scheduling_url": item["scheduling_url"],
                    "duration": item["duration"],
                })
        return events


@app.get("/availability")
async def get_availability(event_type_uri: str, day: str):

    try:
        start_time = f"{day}T00:00:00.000000Z"
        end_time = f"{day}T23:59:59.000000Z"
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")

    async with httpx.AsyncClient() as client:
        params = {
            "event_type": event_type_uri,
            "start_time": start_time,
            "end_time": end_time
        }

        response = await client.get(
            f"{BASE_URL}/event_type_available_times",
            params=params,
            headers=HEADERS
        )

        if response.status_code != 200:
            raise HTTPException(status_code=400, detail=response.text)

        data = response.json()

        slots = []
        if "collection" in data:
            for day_data in data["collection"]:
                for time in day_data.get("available_times", []):
                    slots.append(time["start_time"])

        return {"date": day, "available_slots": slots}


@app.post("/generate-booking-link", response_model=BookingResponse)
async def create_booking_link(req: BookingRequest):
    async with httpx.AsyncClient() as client:
        payload = {
            "max_event_count": 1,
            "owner": req.event_type_uri,
            "owner_type": "EventType"
        }

        response = await client.post(
            f"{BASE_URL}/scheduling_links",
            json=payload,
            headers=HEADERS
        )

        if response.status_code != 201:
            raise HTTPException(status_code=400, detail="Failed to create booking link")

        booking_url = response.json()["resource"]["booking_url"]
        final_url = f"{booking_url}?name={req.invitee_name}&email={req.invitee_email}"

        return {
            "booking_url": final_url,
            "message": "Direct user to this URL to finalize booking."
        }
