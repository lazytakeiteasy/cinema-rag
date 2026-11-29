/* =====================================================================
   01_schema.sql - CSDL website bán vé xem phim (SQL Server 2017+)
   Chạy trên máy trống. Lưu ý: dùng sqlcmd thì thêm tham số  -f 65001
   ===================================================================== */
SET NOCOUNT ON;
GO
IF DB_ID(N'CinemaDB') IS NULL
    CREATE DATABASE CinemaDB COLLATE Vietnamese_CI_AS;
GO
USE CinemaDB;
GO

/* ---------- 1. Bảng ---------- */

CREATE TABLE dbo.Users (
    UserID       INT IDENTITY(1,1) CONSTRAINT PK_Users PRIMARY KEY,
    Username     NVARCHAR(50)  NOT NULL CONSTRAINT UQ_Users_Username UNIQUE,
    PasswordHash NVARCHAR(255) NOT NULL,
    FullName     NVARCHAR(100) NOT NULL,
    Email        NVARCHAR(255) NULL,
    Phone        VARCHAR(15)   NULL,
    [Role]       VARCHAR(20)   NOT NULL CONSTRAINT CK_Users_Role CHECK ([Role] IN ('ADMIN','CUSTOMER')),
    IsActive     BIT           NOT NULL CONSTRAINT DF_Users_IsActive DEFAULT 1,
    CreatedAt    DATETIME2(0)  NOT NULL CONSTRAINT DF_Users_CreatedAt DEFAULT SYSDATETIME()
);
-- Email duy nhất nhưng cho phép nhiều dòng NULL
CREATE UNIQUE INDEX UX_Users_Email ON dbo.Users(Email) WHERE Email IS NOT NULL;
GO

CREATE TABLE dbo.Movies (
    MovieID         INT IDENTITY(1,1) CONSTRAINT PK_Movies PRIMARY KEY,
    Title           NVARCHAR(200) NOT NULL,
    [Description]   NVARCHAR(MAX) NULL,
    DurationMinutes INT           NOT NULL CONSTRAINT CK_Movies_Duration CHECK (DurationMinutes > 0),
    ReleaseDate     DATE          NULL,
    AgeRating       VARCHAR(10)   NULL,
    [Language]      NVARCHAR(50)  NULL,
    PosterURL       NVARCHAR(500) NULL,
    [Status]        VARCHAR(20)   NOT NULL CONSTRAINT DF_Movies_Status DEFAULT 'COMING_SOON'
                    CONSTRAINT CK_Movies_Status CHECK ([Status] IN ('COMING_SOON','NOW_SHOWING','ENDED'))
);
GO

CREATE TABLE dbo.Genres (
    GenreID   INT IDENTITY(1,1) CONSTRAINT PK_Genres PRIMARY KEY,
    GenreName NVARCHAR(50) NOT NULL CONSTRAINT UQ_Genres_Name UNIQUE
);
GO

CREATE TABLE dbo.MovieGenres (
    MovieID INT NOT NULL CONSTRAINT FK_MovieGenres_Movie REFERENCES dbo.Movies(MovieID) ON DELETE CASCADE,
    GenreID INT NOT NULL CONSTRAINT FK_MovieGenres_Genre REFERENCES dbo.Genres(GenreID) ON DELETE CASCADE,
    CONSTRAINT PK_MovieGenres PRIMARY KEY (MovieID, GenreID)
);
GO

CREATE TABLE dbo.Rooms (
    RoomID   INT IDENTITY(1,1) CONSTRAINT PK_Rooms PRIMARY KEY,
    RoomName NVARCHAR(50) NOT NULL CONSTRAINT UQ_Rooms_Name UNIQUE,   -- P01..P15
    RoomType VARCHAR(20)  NOT NULL CONSTRAINT CK_Rooms_Type CHECK (RoomType IN ('STANDARD','VIP','IMAX')),
    [Status] VARCHAR(20)  NOT NULL CONSTRAINT DF_Rooms_Status DEFAULT 'ACTIVE'
             CONSTRAINT CK_Rooms_Status CHECK ([Status] IN ('ACTIVE','MAINTENANCE','CLOSED'))
);
GO

CREATE TABLE dbo.Seats (
    SeatID     INT IDENTITY(1,1) CONSTRAINT PK_Seats PRIMARY KEY,
    RoomID     INT         NOT NULL CONSTRAINT FK_Seats_Room REFERENCES dbo.Rooms(RoomID),
    RowLabel   VARCHAR(5)  NOT NULL,
    SeatNumber INT         NOT NULL,
    SeatType   VARCHAR(20) NOT NULL CONSTRAINT CK_Seats_Type CHECK (SeatType IN ('STANDARD','VIP')),
    IsActive   BIT         NOT NULL CONSTRAINT DF_Seats_IsActive DEFAULT 1,
    CONSTRAINT UQ_Seats_Position UNIQUE (RoomID, RowLabel, SeatNumber)
);
GO

CREATE TABLE dbo.Screenings (
    ScreeningID INT IDENTITY(1,1) CONSTRAINT PK_Screenings PRIMARY KEY,
    MovieID     INT          NOT NULL CONSTRAINT FK_Screenings_Movie REFERENCES dbo.Movies(MovieID),
    RoomID      INT          NOT NULL CONSTRAINT FK_Screenings_Room  REFERENCES dbo.Rooms(RoomID),
    StartTime   DATETIME2(0) NOT NULL,
    EndTime     DATETIME2(0) NOT NULL,
    BasePrice   DECIMAL(12,2) NOT NULL CONSTRAINT CK_Screenings_Price CHECK (BasePrice >= 0),
    [Status]    VARCHAR(20)  NOT NULL CONSTRAINT DF_Screenings_Status DEFAULT 'SCHEDULED'
                CONSTRAINT CK_Screenings_Status CHECK ([Status] IN ('SCHEDULED','CANCELLED','COMPLETED')),
    CreatedBy   INT          NOT NULL CONSTRAINT FK_Screenings_User REFERENCES dbo.Users(UserID),
    CreatedAt   DATETIME2(0) NOT NULL CONSTRAINT DF_Screenings_CreatedAt DEFAULT SYSDATETIME(),
    CONSTRAINT CK_Screenings_Time CHECK (EndTime > StartTime)
);
CREATE INDEX IX_Screenings_Room_Time  ON dbo.Screenings(RoomID, StartTime, EndTime) INCLUDE ([Status]);
CREATE INDEX IX_Screenings_Movie_Time ON dbo.Screenings(MovieID, StartTime);
GO

CREATE TABLE dbo.Bookings (
    BookingID   BIGINT IDENTITY(1,1) CONSTRAINT PK_Bookings PRIMARY KEY,
    UserID      INT          NOT NULL CONSTRAINT FK_Bookings_User REFERENCES dbo.Users(UserID),
    BookedAt    DATETIME2(0) NOT NULL CONSTRAINT DF_Bookings_BookedAt DEFAULT SYSDATETIME(),
    TotalAmount DECIMAL(12,2) NOT NULL CONSTRAINT CK_Bookings_Total CHECK (TotalAmount >= 0),
    [Status]    VARCHAR(20)  NOT NULL CONSTRAINT DF_Bookings_Status DEFAULT 'PENDING'
                CONSTRAINT CK_Bookings_Status CHECK ([Status] IN ('PENDING','CONFIRMED','CANCELLED','EXPIRED')),
    ExpiresAt   DATETIME2(0) NULL
);
CREATE INDEX IX_Bookings_User   ON dbo.Bookings(UserID, BookedAt DESC);
CREATE INDEX IX_Bookings_Expiry ON dbo.Bookings([Status], ExpiresAt);
GO

CREATE TABLE dbo.Tickets (
    TicketID    BIGINT IDENTITY(1,1) CONSTRAINT PK_Tickets PRIMARY KEY,
    BookingID   BIGINT       NOT NULL CONSTRAINT FK_Tickets_Booking   REFERENCES dbo.Bookings(BookingID),
    ScreeningID INT          NOT NULL CONSTRAINT FK_Tickets_Screening REFERENCES dbo.Screenings(ScreeningID),
    SeatID      INT          NOT NULL CONSTRAINT FK_Tickets_Seat      REFERENCES dbo.Seats(SeatID),
    Price       DECIMAL(12,2) NOT NULL CONSTRAINT CK_Tickets_Price CHECK (Price >= 0),   -- giá tại thời điểm bán
    [Status]    VARCHAR(20)  NOT NULL CONSTRAINT DF_Tickets_Status DEFAULT 'HELD'
                CONSTRAINT CK_Tickets_Status CHECK ([Status] IN ('HELD','SOLD','CANCELLED')),
    CreatedAt   DATETIME2(0) NOT NULL CONSTRAINT DF_Tickets_CreatedAt DEFAULT SYSDATETIME()
);
CREATE INDEX IX_Tickets_Booking   ON dbo.Tickets(BookingID);
CREATE INDEX IX_Tickets_Screening ON dbo.Tickets(ScreeningID, SeatID) INCLUDE ([Status]);
-- KHÔNG BÁN TRÙNG GHẾ: mỗi (suất chiếu, ghế) chỉ có tối đa 1 vé còn hiệu lực (HELD hoặc SOLD).
-- Vì cột Status chỉ nhận HELD/SOLD/CANCELLED nên "<> CANCELLED" tương đương "IN (HELD, SOLD)".
CREATE UNIQUE INDEX UX_Tickets_ActiveSeat ON dbo.Tickets(ScreeningID, SeatID) WHERE [Status] <> 'CANCELLED';
GO

CREATE TABLE dbo.Payments (
    PaymentID       BIGINT IDENTITY(1,1) CONSTRAINT PK_Payments PRIMARY KEY,
    BookingID       BIGINT        NOT NULL CONSTRAINT FK_Payments_Booking REFERENCES dbo.Bookings(BookingID),
    Amount          DECIMAL(12,2) NOT NULL CONSTRAINT CK_Payments_Amount CHECK (Amount >= 0),
    PaymentMethod   VARCHAR(30)   NOT NULL,
    PaymentStatus   VARCHAR(20)   NOT NULL CONSTRAINT DF_Payments_Status DEFAULT 'PENDING'
                    CONSTRAINT CK_Payments_Status CHECK (PaymentStatus IN ('PENDING','SUCCESS','FAILED','REFUNDED')),
    TransactionCode NVARCHAR(100) NULL,
    PaidAt          DATETIME2(0)  NULL,
    CreatedAt       DATETIME2(0)  NOT NULL CONSTRAINT DF_Payments_CreatedAt DEFAULT SYSDATETIME()
);
CREATE INDEX IX_Payments_Booking ON dbo.Payments(BookingID);
-- Một mã giao dịch cổng thanh toán chỉ được ghi nhận một lần (chống xử lý callback trùng)
CREATE UNIQUE INDEX UX_Payments_Txn ON dbo.Payments(TransactionCode) WHERE TransactionCode IS NOT NULL;
GO

/* ---------- 2. Trigger nghiệp vụ ---------- */

-- Không cho hai suất chiếu chồng lấn thời gian trong cùng phòng.
-- HOLDLOCK + UPDLOCK giữ khóa phạm vi để hai yêu cầu đồng thời không cùng lọt qua.
CREATE OR ALTER TRIGGER dbo.TR_Screenings_NoOverlap ON dbo.Screenings
AFTER INSERT, UPDATE AS
BEGIN
    SET NOCOUNT ON;
    IF EXISTS (
        SELECT 1
        FROM inserted i
        JOIN dbo.Screenings s WITH (UPDLOCK, HOLDLOCK)
          ON s.RoomID = i.RoomID
         AND s.ScreeningID <> i.ScreeningID
         AND s.[Status] <> 'CANCELLED'
         AND i.[Status] <> 'CANCELLED'
         AND s.StartTime < i.EndTime
         AND i.StartTime < s.EndTime
    )
    BEGIN
        RAISERROR(N'Phòng chiếu đã có suất khác trong khoảng thời gian này.', 16, 1);
        ROLLBACK TRANSACTION;
    END
END
GO

-- Ghế của vé phải thuộc đúng phòng của suất chiếu và đang hoạt động.
CREATE OR ALTER TRIGGER dbo.TR_Tickets_SeatInRoom ON dbo.Tickets
AFTER INSERT, UPDATE AS
BEGIN
    SET NOCOUNT ON;
    IF EXISTS (
        SELECT 1
        FROM inserted i
        JOIN dbo.Screenings sc ON sc.ScreeningID = i.ScreeningID
        JOIN dbo.Seats s       ON s.SeatID = i.SeatID
        WHERE i.[Status] <> 'CANCELLED'
          AND (s.RoomID <> sc.RoomID OR s.IsActive = 0)
    )
    BEGIN
        RAISERROR(N'Ghế không thuộc phòng của suất chiếu hoặc ghế đang ngừng sử dụng.', 16, 1);
        ROLLBACK TRANSACTION;
    END
END
GO

/* ---------- 3. Giải phóng ghế giữ chỗ quá hạn ----------
   Gọi định kỳ (SQL Server Agent mỗi phút, hoặc background task của ứng dụng). */
CREATE OR ALTER PROCEDURE dbo.usp_ExpireHolds AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    BEGIN TRANSACTION;
        UPDATE t SET t.[Status] = 'CANCELLED'
        FROM dbo.Tickets t
        JOIN dbo.Bookings b ON b.BookingID = t.BookingID
        WHERE b.[Status] = 'PENDING' AND b.ExpiresAt IS NOT NULL AND b.ExpiresAt <= SYSDATETIME()
          AND t.[Status] = 'HELD';

        UPDATE dbo.Bookings SET [Status] = 'EXPIRED'
        WHERE [Status] = 'PENDING' AND ExpiresAt IS NOT NULL AND ExpiresAt <= SYSDATETIME();
    COMMIT;
END
GO

/* ---------- 4. View cho API / chatbot (chỉ đọc) ---------- */

-- Trạng thái từng ghế của từng suất: FREE / HELD / SOLD.
-- Vé HELD đã quá hạn giữ chỗ được tính là ghế trống (kể cả khi job dọn dẹp chưa chạy).
CREATE OR ALTER VIEW dbo.vw_SeatState AS
SELECT sc.ScreeningID, s.SeatID, s.RowLabel, s.SeatNumber, s.SeatType,
       CASE tk.[Status] WHEN 'SOLD' THEN 'SOLD' WHEN 'HELD' THEN 'HELD' ELSE 'FREE' END AS [State]
FROM dbo.Screenings sc
JOIN dbo.Seats s ON s.RoomID = sc.RoomID AND s.IsActive = 1
OUTER APPLY (
    SELECT TOP (1) t.[Status]
    FROM dbo.Tickets t
    JOIN dbo.Bookings b ON b.BookingID = t.BookingID
    WHERE t.ScreeningID = sc.ScreeningID
      AND t.SeatID = s.SeatID
      AND (t.[Status] = 'SOLD'
           OR (t.[Status] = 'HELD' AND (b.ExpiresAt IS NULL OR b.ExpiresAt > SYSDATETIME())))
    ORDER BY CASE t.[Status] WHEN 'SOLD' THEN 0 ELSE 1 END
) tk;
GO

CREATE OR ALTER VIEW dbo.vw_ScreeningAvailability AS
SELECT sc.ScreeningID, sc.MovieID, m.Title, sc.RoomID, r.RoomName, r.RoomType,
       r.[Status] AS RoomStatus, sc.StartTime, sc.EndTime, sc.BasePrice, sc.[Status],
       COUNT(ss.SeatID) AS TotalSeats,
       SUM(CASE WHEN ss.[State] = 'SOLD' THEN 1 ELSE 0 END) AS SoldSeats,
       SUM(CASE WHEN ss.[State] = 'HELD' THEN 1 ELSE 0 END) AS HeldSeats,
       SUM(CASE WHEN ss.[State] = 'FREE' THEN 1 ELSE 0 END) AS AvailableSeats
FROM dbo.Screenings sc
JOIN dbo.Movies m ON m.MovieID = sc.MovieID
JOIN dbo.Rooms  r ON r.RoomID  = sc.RoomID
LEFT JOIN dbo.vw_SeatState ss ON ss.ScreeningID = sc.ScreeningID
GROUP BY sc.ScreeningID, sc.MovieID, m.Title, sc.RoomID, r.RoomName, r.RoomType,
         r.[Status], sc.StartTime, sc.EndTime, sc.BasePrice, sc.[Status];
GO

-- Đơn đặt vé của khách, gom theo (đơn, suất chiếu). Luôn lọc theo UserID ở tầng ứng dụng.
CREATE OR ALTER VIEW dbo.vw_BookingDetail AS
SELECT b.BookingID, b.UserID, b.BookedAt, b.TotalAmount, b.[Status] AS BookingStatus, b.ExpiresAt,
       CASE WHEN b.ExpiresAt IS NULL THEN NULL
            ELSE DATEDIFF(SECOND, SYSDATETIME(), b.ExpiresAt) END AS SecondsLeft,
       sc.ScreeningID, m.Title, r.RoomName, sc.StartTime,
       COUNT(t.TicketID) AS TicketCount,
       STRING_AGG(CONCAT(s.RowLabel, s.SeatNumber), N', ')
           WITHIN GROUP (ORDER BY s.RowLabel, s.SeatNumber) AS Seats,
       pay.PaymentStatus
FROM dbo.Bookings b
JOIN dbo.Tickets    t  ON t.BookingID = b.BookingID
JOIN dbo.Screenings sc ON sc.ScreeningID = t.ScreeningID
JOIN dbo.Movies     m  ON m.MovieID = sc.MovieID
JOIN dbo.Rooms      r  ON r.RoomID = sc.RoomID
JOIN dbo.Seats      s  ON s.SeatID = t.SeatID
OUTER APPLY (
    SELECT TOP (1) p.PaymentStatus
    FROM dbo.Payments p
    WHERE p.BookingID = b.BookingID
    ORDER BY p.CreatedAt DESC, p.PaymentID DESC
) pay
GROUP BY b.BookingID, b.UserID, b.BookedAt, b.TotalAmount, b.[Status], b.ExpiresAt,
         sc.ScreeningID, m.Title, r.RoomName, sc.StartTime, pay.PaymentStatus;
GO
