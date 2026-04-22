import { NextRequest, NextResponse } from 'next/server';

export async function GET(req: NextRequest) {
  const lender_id = req.nextUrl.searchParams.get('lender_id') || 'L1';
  const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

  try {
    const res = await fetch(`${API_BASE_URL}/metrics/delinquency?lender_id=${lender_id}`);
    const data = await res.json();
    if (!res.ok) {
        return NextResponse.json({ error: 'Failed to fetch delinquency data' }, { status: res.status });
    }
    return NextResponse.json(data);
  } catch (error: any) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
}
