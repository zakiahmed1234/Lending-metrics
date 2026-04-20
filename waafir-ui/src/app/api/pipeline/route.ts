import { NextRequest, NextResponse } from 'next/server';

export async function POST(req: NextRequest) {
  const { action, lender_id } = await req.json();
  const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
  const MASTER_API_KEY = process.env.MASTER_API_KEY || 'dog123';

  try {
    if (action === 'run-metrics') {
      const url = `${API_BASE_URL}/maintenance/run-metrics/${lender_id}`;
      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'X-Master-API-Key': MASTER_API_KEY,
        },
      });

      const result = await response.json();
      if (!response.ok) {
        return NextResponse.json(result, { status: response.status });
      }
      return NextResponse.json(result);
    } else if (action === 'clear-data') {
      const url = `${API_BASE_URL}/maintenance/clear-minio`;
      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'X-Master-API-Key': MASTER_API_KEY,
        },
      });

      const result = await response.json();
      if (!response.ok) {
        return NextResponse.json(result, { status: response.status });
      }
      return NextResponse.json(result);
    } else {
      return NextResponse.json({ error: `Unknown action: ${action}` }, { status: 400 });
    }
  } catch (error: any) {
    console.error(`Pipeline error (${action}):`, error);
    return NextResponse.json({
      error: error.message,
    }, { status: 500 });
  }
}
